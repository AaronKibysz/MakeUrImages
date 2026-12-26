"""Servicio de almacenamiento sobre Cloudflare R2 (S3-compatible).

Hipotesis: el cliente boto3 se construye de forma sincrona; las operaciones
son bloqueantes y se invocan desde el worker o endpoints segun corresponda.
"""

from __future__ import annotations

from typing import Any, Optional

import boto3
from botocore.exceptions import ClientError

from app.core.config import settings


def is_not_found_error(exc: ClientError) -> bool:
    """Devuelve True si el error de S3/R2 indica objeto inexistente."""
    response = getattr(exc, "response", None) or {}
    code = str((response.get("Error") or {}).get("Code", ""))
    http_status = (response.get("ResponseMetadata") or {}).get("HTTPStatusCode")
    return code in ("404", "NoSuchKey", "NotFound") or http_status == 404


class StorageService:
    """Operaciones de storage sobre un bucket de Cloudflare R2."""

    def __init__(
        self,
        *,
        client: Any = None,
        bucket_name: Optional[str] = None,
        endpoint_url: Optional[str] = None,
        public_base_url: Optional[str] = None,
        account_id: Optional[str] = None,
        access_key_id: Optional[str] = None,
        secret_access_key: Optional[str] = None,
        region_name: str = "auto",
    ) -> None:
        self.bucket_name = bucket_name if bucket_name is not None else settings.R2_BUCKET_NAME
        self.account_id = account_id if account_id is not None else settings.R2_ACCOUNT_ID
        self.endpoint_url = endpoint_url if endpoint_url is not None else settings.R2_ENDPOINT_URL
        if not self.endpoint_url and self.account_id:
            self.endpoint_url = f"https://{self.account_id}.r2.cloudflarestorage.com"
        self.public_base_url = (
            public_base_url if public_base_url is not None else getattr(settings, "R2_PUBLIC_BASE_URL", "")
        )
        self.access_key_id = (
            access_key_id if access_key_id is not None else settings.R2_ACCESS_KEY_ID
        )
        self.secret_access_key = (
            secret_access_key if secret_access_key is not None else settings.R2_SECRET_ACCESS_KEY
        )
        self.region_name = region_name

        if client is not None:
            self.client = client
        else:
            if not self.endpoint_url:
                raise ValueError("R2 endpoint URL is required (R2_ENDPOINT_URL or account_id).")
            if not self.bucket_name:
                raise ValueError("R2 bucket name is required (R2_BUCKET_NAME).")
            self.client = boto3.client(
                "s3",
                endpoint_url=self.endpoint_url,
                aws_access_key_id=self.access_key_id,
                aws_secret_access_key=self.secret_access_key,
                region_name=self.region_name,
            )

    # ------------------------------------------------------------------ #
    # Presigned URLs
    # ------------------------------------------------------------------ #
    def presign_upload(
        self,
        key: str,
        content_type: Optional[str] = None,
        expires_in: int = 900,
        **extra_params: Any,
    ) -> str:
        params: dict[str, Any] = {"Bucket": self.bucket_name, "Key": key}
        if content_type:
            params["ContentType"] = content_type
        params.update(extra_params)
        return self.client.generate_presigned_url(
            "put_object", Params=params, ExpiresIn=expires_in
        )

    def presign_download(
        self,
        key: str,
        content_type: Optional[str] = None,
        filename: Optional[str] = None,
        expires_in: int = 3600,
        **extra_params: Any,
    ) -> str:
        params: dict[str, Any] = {"Bucket": self.bucket_name, "Key": key}
        if content_type:
            params["ResponseContentType"] = content_type
        if filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
        params.update(extra_params)
        return self.client.generate_presigned_url(
            "get_object", Params=params, ExpiresIn=expires_in
        )

    # ------------------------------------------------------------------ #
    # Metadatos / existencia
    # ------------------------------------------------------------------ #
    def head_object(self, key: str) -> Optional[dict[str, Any]]:
        """Devuelve los metadatos del objeto o ``None`` si no existe en el bucket."""
        try:
            return self.client.head_object(Bucket=self.bucket_name, Key=key)
        except ClientError as exc:
            if is_not_found_error(exc):
                return None
            raise

    def exists(self, key: str) -> bool:
        return self.head_object(key) is not None

    def object_size(self, key: str) -> Optional[int]:
        """Tamano en bytes del objeto o ``None`` si no existe."""
        head = self.head_object(key)
        if head is None:
            return None
        size = head.get("ContentLength")
        return int(size) if size is not None else None

    # ------------------------------------------------------------------ #
    # Delete
    # ------------------------------------------------------------------ #
    def delete(self, key: str, **extra_params: Any) -> Any:
        params: dict[str, Any] = {"Bucket": self.bucket_name, "Key": key}
        params.update(extra_params)
        return self.client.delete_object(**params)

    # ------------------------------------------------------------------ #
    # Public URL
    # ------------------------------------------------------------------ #
    def public_url(self, key: str) -> str:
        base = (self.public_base_url or "").strip()
        clean_key = key.lstrip("/")
        if base:
            return f"{base.rstrip('/')}/{clean_key}"
        if self.endpoint_url:
            return f"{self.endpoint_url.rstrip('/')}/{self.bucket_name}/{clean_key}"
        raise ValueError("Cannot build public URL: no endpoint_url or public_base_url configured.")

    # ------------------------------------------------------------------ #
    # Aliases (compatibilidad con nombres del plan / convenciones)
    # ------------------------------------------------------------------ #
    def presign_upload_url(self, *args: Any, **kwargs: Any) -> str:
        return self.presign_upload(*args, **kwargs)

    def presign_download_url(self, *args: Any, **kwargs: Any) -> str:
        return self.presign_download(*args, **kwargs)

    def delete_object(self, *args: Any, **kwargs: Any) -> Any:
        return self.delete(*args, **kwargs)

    def get_public_url(self, *args: Any, **kwargs: Any) -> str:
        return self.public_url(*args, **kwargs)