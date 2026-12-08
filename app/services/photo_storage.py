from __future__ import annotations

from boto3.session import Session as AwsSession
from botocore.exceptions import BotoCoreError, ClientError


class R2Storage:
    def __init__(
        self,
        endpoint_url: str,
        bucket: str,
        access_key_id: str,
        secret_access_key: str,
    ) -> None:
        session = AwsSession(
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
        )
        self.bucket = bucket
        self.client = session.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name="auto",
        )

    def upload(self, key: str, content: bytes) -> None:
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=content,
            ContentType="image/jpeg",
        )

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def presigned_url(self, key: str, expires_in: int = 900) -> str:
        return self.client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ResponseContentType": "image/jpeg",
            },
            ExpiresIn=expires_in,
        )


def is_r2_error(error: Exception) -> bool:
    return isinstance(error, (BotoCoreError, ClientError))
