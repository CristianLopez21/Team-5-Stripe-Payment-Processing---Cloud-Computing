"""AWS SDK client factory shared by the Lambda functions."""

import os


def client(name, config=None):
    """Create an AWS SDK client, using the configured emulator endpoint locally."""
    import boto3

    return boto3.client(
        name,
        endpoint_url=os.environ.get("AWS_ENDPOINT_URL"),
        config=config,
    )
