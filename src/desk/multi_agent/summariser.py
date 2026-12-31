class Summariser:
    system_prompt = "You summarize only supplied findings and preserve customer and evidence references."
    tools = ("read_customer",)

    def summarize(self, findings, orders):
        customers = {o["order_id"]: o.get("customer", "Unknown") for o in orders}
        result = {}
        for finding in findings:
            customer = customers.get(finding["order_id"], "Unknown")
            result.setdefault(customer, []).append(finding)
        return {"customers": result, "finding_count": len(findings)}
