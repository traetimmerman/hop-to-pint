from hop_to_pint.application.publisher import publisher_status


def handler(event: object, context: object) -> dict[str, str]:
    return publisher_status()
