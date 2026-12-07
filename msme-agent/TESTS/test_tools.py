
from tools.inventory import get_product_stock
from tools.customers import find_customer

# Test inventory tool
stock = get_product_stock.invoke({
    "product_name": "Statuario"
})

print("INVENTORY RESULT:")
print(stock)


# Test customer tool
customer = find_customer.invoke({
    "phone": "9876543210"
})

print("\nCUSTOMER RESULT:")
print(customer)
