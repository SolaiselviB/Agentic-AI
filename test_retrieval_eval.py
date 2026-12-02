
from desk.retrieval import retrieve_chunks


test_cases = [
    {
        "question": "What is the return window and restocking fee?",
        "expected": [
            "01-returns-policy.md",
            "02-returns-rma-policy-revised.md",
        ],
    },
    {
        "question": "What discounts are available for bulk purchases?",
        "expected": ["07-bulk-pricing.md"],
    },
    {
        "question": "What are the shipping restrictions for Class 3 Flammable Liquid?",
        "expected": ["06-hazardous-goods-policy.md"],
    },
    {
        "question": "What is the warranty coverage for products?",
        "expected": ["03-warranty-policy.md"],
    },
    {
        "question": "Find product SKU MS-VLV-0200",
        "expected": ["catalog.csv"],
    },
]


for index, test in enumerate(test_cases, start=1):

    print(f"\n{'=' * 60}")
    print(f"TEST {index}: {test['question']}")
    print("=" * 60)

    results = retrieve_chunks(test["question"], top_k=4)

    relevant = 0

    for result in results:
        source = result["source"]

        is_relevant = source in test["expected"]

        if is_relevant:
            relevant += 1

        print(
            f"{source} | "
            f"Similarity: {result['similarity']:.4f} | "
            f"Relevant: {is_relevant}"
        )

    precision = relevant / len(results) if results else 0

    print(f"\nRelevant chunks: {relevant}")
    print(f"Precision@4: {precision:.2%}")


print("\nEvaluation retrieval tests completed.")
