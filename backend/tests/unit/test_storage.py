"""Tests unitarios para StorageService (R2) sin credenciales reales."""

import os

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/makeurimages")
os.environ.setdefault("JWT_SECRET", "test-secret-key-at-least-32-characters-long")

from unittest.mock import MagicMock, patch

import pytest

from app.services.storage import StorageService


def _make_service():
    mock_client = MagicMock()
    mock_client.generate_presigned_url.return_value = "https://signed.example/url"
    mock_client.delete_object.return_value = {"DeleteMarker": True}
    with patch("app.services.storage.boto3.client", return_value=mock_client):
        svc = StorageService(
            bucket_name="test-bucket",
            endpoint_url="https://acct.r2.cloudflarestorage.com",
        )
    return svc, mock_client


def test_presign_upload_calls_put_object():
    svc, client = _make_service()
    url = svc.presign_upload("tmp/key.png", content_type="image/png")
    assert url == "https://signed.example/url"
    client.generate_presigned_url.assert_called_once()
    args, kwargs = client.generate_presigned_url.call_args
    assert args[0] == "put_object"
    assert kwargs["Params"]["Bucket"] == "test-bucket"
    assert kwargs["Params"]["Key"] == "tmp/key.png"
    assert kwargs["Params"]["ContentType"] == "image/png"


def test_presign_download_calls_get_object():
    svc, client = _make_service()
    url = svc.presign_download("tmp/key.png", filename="out.png")
    assert url == "https://signed.example/url"
    args, kwargs = client.generate_presigned_url.call_args
    assert args[0] == "get_object"
    assert kwargs["Params"]["Key"] == "tmp/key.png"
    assert "attachment" in kwargs["Params"]["ResponseContentDisposition"]


def test_delete_calls_delete_object():
    svc, client = _make_service()
    result = svc.delete("tmp/key.png")
    assert result == {"DeleteMarker": True}
    client.delete_object.assert_called_once_with(Bucket="test-bucket", Key="tmp/key.png")


def test_public_url_with_base():
    svc, _ = _make_service()
    svc.public_base_url = "https://pub.example.com"
    assert svc.public_url("a/b.png") == "https://pub.example.com/a/b.png"


def test_public_url_fallback_endpoint():
    svc, _ = _make_service()
    svc.public_base_url = ""
    assert svc.public_url("a/b.png") == "https://acct.r2.cloudflarestorage.com/test-bucket/a/b.png"


def test_injected_client_not_creating_boto():
    mock_client = MagicMock()
    mock_client.generate_presigned_url.return_value = "x"
    with patch("app.services.storage.boto3.client") as factory:
        svc = StorageService(client=mock_client, bucket_name="b", endpoint_url="https://e")
        assert svc.client is mock_client
        factory.assert_not_called()
    assert svc.presign_upload("k") == "x"


def test_head_object_exists_and_object_size():
    svc, client = _make_service()
    client.head_object.return_value = {"ContentLength": 123}
    assert svc.exists("tmp/k.png") is True
    assert svc.object_size("tmp/k.png") == 123
    client.head_object.assert_called_with(Bucket="test-bucket", Key="tmp/k.png")


def test_head_object_missing_returns_none_and_false():
    from botocore.exceptions import ClientError

    svc, client = _make_service()
    client.head_object.side_effect = ClientError(
        {"Error": {"Code": "404"}, "ResponseMetadata": {"HTTPStatusCode": 404}},
        "HeadObject",
    )
    assert svc.head_object("missing.png") is None
    assert svc.exists("missing.png") is False
    assert svc.object_size("missing.png") is None


def test_head_object_reraises_non_not_found_errors():
    from botocore.exceptions import ClientError

    svc, client = _make_service()
    client.head_object.side_effect = ClientError(
        {"Error": {"Code": "AccessDenied"}, "ResponseMetadata": {"HTTPStatusCode": 403}},
        "HeadObject",
    )
    with pytest.raises(ClientError):
        svc.exists("tmp/k.png")


def test_aliases():
    svc, client = _make_service()
    client.generate_presigned_url.return_value = "u"
    assert svc.presign_upload_url("k") == "u"
    assert svc.presign_download_url("k") == "u"
    assert svc.get_public_url("k").endswith("/k")
    svc.delete_object("k")
    client.delete_object.assert_called()