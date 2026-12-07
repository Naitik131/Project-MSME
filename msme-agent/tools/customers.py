
from langchain_core.tools import tool

from database.operations import get_customer_by_phone


@tool
def find_customer(phone: str) -> dict:
    """
    Find a customer using their registered phone number.

    Args:
        phone: Customer's registered phone number.
    """

    customer = get_customer_by_phone(phone)

    if customer is None:
        return {
            "found": False,
            "message": "Customer not found."
        }

    return {
        "found": True,
        "customer": customer
    }
