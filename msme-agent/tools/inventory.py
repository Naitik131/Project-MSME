
from langchain_core.tools import tool

from database.operations import check_inventory


@tool
def get_product_stock(product_name: str) -> dict:
    """
    Check available stock and price of a marble product.

    Args:
        product_name: Name of the marble product.
    """

    result = check_inventory(product_name)

    if result is None:
        return {
            "found": False,
            "message": f"{product_name} was not found in inventory."
        }

    return {
        "found": True,
        "product": result["name"],
        "available_stock_sqft": result["stock_sqft"],
        "price_per_sqft": result["price_per_sqft"],
        "in_stock": result["available"]
    }
