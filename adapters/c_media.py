"""C owns extract_media. Store any API secret on the server, never in the UI."""


def extract_media(file_path, context):
    """Same record contract as A. Descriptions belong to observations, not impact."""
    return {"records": [], "warnings": [
        "Media saved locally. The extractor is not connected; no AI service was called."
    ]}
