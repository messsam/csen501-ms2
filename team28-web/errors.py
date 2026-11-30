DEFAULT_ERROR_MESSAGES = {
    -1: "Some of the information you entered is invalid or missing. Check the fields and try again.",
    -2: "This record already exists. Choose a different value and try again.",
    -3: "You are not allowed to perform this action with your current account or permissions.",
    -4: "This action cannot be completed because the item is not in the required status.",
    -5: "Zone mismatch: this business does not deliver to your active address. Change your active address or pick another business.",
    -6: "Limit exceeded. Lower the quantity (maximum 10 per product) and try again.",
    -7: "Payment could not be completed. Check your wallet balance or select a valid card or Cash.",
    -8: "No rider is currently available in your zone. Please try again in a few minutes.",
    -9: "There is nothing to process. Make sure your cart or selection is not empty.",
}


def get_error_message(code: int, custom: dict[int, str] | None = None) -> str:
    """Translate a Milestone 2 return code into a clear, actionable message."""
    if custom and code in custom:
        return custom[code]
    return DEFAULT_ERROR_MESSAGES.get(
        code,
        "Something went wrong while completing your request. Please check your input and try again.",
    )