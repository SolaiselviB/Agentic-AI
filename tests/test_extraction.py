
import json

response = """
**Email 1**
* Email Number: 1
* Product Name: brass ball valves
* SKU: MS-VLV-0200
* Quantity: 10
* Unit: null

**Email 2**
* Email Number: 2
* Product Name: industrial pumps
* SKU: null
* Quantity: 5
* Unit: null

* Email Number: 2
* Product Name: safety helmets
* SKU: null
* Quantity: 12
* Unit: null

**Email 3**
* Email Number: 3
* Product Name: steel connectors
* SKU: MS-CON-0100
* Quantity: 20
* Unit: null

* Email Number: 3
* Product Name: pressure gauges
* SKU: MS-PRS-0300
* Quantity: 10
* Unit: null

**Email 4**
*(No order lines to extract; this email is a product inquiry)*

**Email 5**
* Email Number: 5
* Product Name: safety gloves
* SKU: null
* Quantity: 15
* Unit: null

* Email Number: 5
* Product Name: brass valves
* SKU: null
* Quantity: 8
* Unit: null
"""

try:
    data = json.loads(response)
    print("Valid JSON!")
    print(data)

except json.JSONDecodeError as error:
    print("JSON parsing failed!")
    print("Error:", error)
