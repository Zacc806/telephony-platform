def normalize_phone(phone: str) -> str:
    """Normalize phone to 7XXXXXXXXXX format."""
    phone = phone.strip().replace("+", "").replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    if phone.startswith("8") and len(phone) == 11:
        phone = "7" + phone[1:]
    if len(phone) == 10:
        phone = "7" + phone
    if not (phone.isdigit() and len(phone) == 11 and phone.startswith("7")):
        raise ValueError(f"Invalid phone number after normalization: '{phone}' (expected 11 digits starting with 7)")
    return phone
