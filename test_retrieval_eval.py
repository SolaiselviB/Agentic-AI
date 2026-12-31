import os
if os.environ.get("DESK_RUN_RETRIEVAL_EVAL") != "1":
    import pytest
    pytest.skip("retrieval evaluation requires explicitly enabled external services", allow_module_level=True)

import json
from desk.retrieval import retrieve_chunks
from desk.embeddings import generate_embeddings

from desk.generation import generate_answer
from desk.llm import get_client, MODEL

# Golden set: each question is mapped to its expected source document(s).

test_cases = [
    # Original returns policy
    {"question": "What is the return window for stocked items?", "expected": [("01-returns-policy.md", 1)]},
    {"question": "What restocking fee applies to non-defective returns?", "expected": [("01-returns-policy.md", 2)]},
    {"question": "What conditions must an item meet to be returned?", "expected": [("01-returns-policy.md", 1)]},
    {"question": "How does the RMA process work for returns?", "expected": [("01-returns-policy.md", 3)]},

    # Revised returns policy
    {"question": "What is the revised return window for non-defective items?", "expected": [("02-returns-rma-policy-revised.md", 1)]},
    {"question": "What restocking fee applies under the revised returns policy?", "expected": [("02-returns-rma-policy-revised.md", 2)]},
    {"question": "When are full-order returns exempt from the restocking fee?", "expected": [("02-returns-rma-policy-revised.md", 2)]},
    {"question": "What is the expiry period for an RMA number?", "expected": [("02-returns-rma-policy-revised.md", 3)]},

    # Warranty
    {"question": "What warranty coverage is available for products?", "expected": [("03-warranty-policy.md", 0)]},
    {"question": "Which document explains product warranty terms?", "expected": [("03-warranty-policy.md", 0)]},
    {"question": "Where can I find the company's warranty policy?", "expected": [("03-warranty-policy.md", 0)]},

    # Domestic shipping
    {"question": "What are the domestic shipping rules?", "expected": [("04-shipping-domestic.md", 0)]},
    {"question": "Which policy describes shipping within the country?", "expected": [("04-shipping-domestic.md", 0)]},
    {"question": "Where are the domestic delivery conditions documented?", "expected": [("04-shipping-domestic.md", 0)]},

    # International shipping
    {"question": "What are the international shipping requirements?", "expected": [("05-shipping-international.md", 0)]},
    {"question": "Which policy covers overseas shipments?", "expected": [("05-shipping-international.md", 0)]},
    {"question": "Where can I find international delivery restrictions?", "expected": [("05-shipping-international.md", 0)]},

    # Hazardous goods
    {"question": "What are the shipping restrictions for Class 3 Flammable Liquid?", "expected": [("06-hazardous-goods-policy.md", 0)]},
    {"question": "Can hazardous goods be shipped by air?", "expected": [("06-hazardous-goods-policy.md", 0)]},
    {"question": "What surcharge applies to Class 3 Flammable Liquid packages?", "expected": [("06-hazardous-goods-policy.md", 0)]},
    {"question": "What are the return conditions for opened hazardous items?", "expected": [("06-hazardous-goods-policy.md", 0)]},

    # Bulk pricing
    {"question": "What discounts are available for bulk purchases?", "expected": [("07-bulk-pricing.md", 0)]},
    {"question": "What discount applies to an order of 100 units of one SKU?", "expected": [("07-bulk-pricing.md", 0)]},
    {"question": "Are volume discounts applied automatically?", "expected": [("07-bulk-pricing.md", 0)]},
    {"question": "What additional discount is available for long-term blanket purchase orders?", "expected": [("07-bulk-pricing.md", 0)]},

    # Credit terms
    {"question": "What are the company's credit terms?", "expected": [("08-credit-terms.md", 0)]},
    {"question": "Which document explains customer credit conditions?", "expected": [("08-credit-terms.md", 0)]},
    {"question": "Where can I find the credit policy?", "expected": [("08-credit-terms.md", 0)]},

    # Backorders and cancellations
    {"question": "What is the policy for backordered items?", "expected": [("09-backorders-and-cancellations.md", 0)]},
    {"question": "Which document explains order cancellations?", "expected": [("09-backorders-and-cancellations.md", 0)]},
    {"question": "Where can I find the backorder and cancellation rules?", "expected": [("09-backorders-and-cancellations.md", 0)]},

    # Pricing and quotes
    {"question": "What are the company's pricing and quotation rules?", "expected": [("10-pricing-and-quotes.md", 0)]},
    {"question": "Which policy explains product quotations?", "expected": [("10-pricing-and-quotes.md", 0)]},
    {"question": "Where can I find the pricing quote conditions?", "expected": [("10-pricing-and-quotes.md", 0)]},

    # Damaged or missing shipments
    {"question": "What should a customer do if a shipment arrives damaged?", "expected": [("11-damaged-or-missing-shipments.md", 0)]},
    {"question": "What is the process for reporting a missing shipment?", "expected": [("11-damaged-or-missing-shipments.md", 0)]},
    {"question": "Which policy covers damaged or missing deliveries?", "expected": [("11-damaged-or-missing-shipments.md", 0)]},

    # Order changes and tax exemption
    {"question": "How can a customer request an order change?", "expected": [("12-order-changes-and-tax-exemption.md", 1)]},
    {"question": "Which document explains tax exemption requirements?", "expected": [("12-order-changes-and-tax-exemption.md", 2)]},
    {"question": "Where can I find the rules for order changes and tax exemption?", "expected": [("12-order-changes-and-tax-exemption.md", 1), ("12-order-changes-and-tax-exemption.md", 2)]},

    # Exact SKU
    {"question": "Find product SKU MS-VLV-0200", "expected": [("catalog.csv", 164)]},
]


# Generate all question embeddings in one API request.
questions = [test["question"] for test in test_cases]
embeddings = generate_embeddings(questions)

recall_scores = []
mrr_scores = []
all_results = []

print(f"Golden set size: {len(test_cases)}")
print("Question embeddings generated in one batch.")


# for index, (test, embedding) in enumerate(zip(test_cases, embeddings), start=1):

#     results = retrieve_chunks(
#         test["question"],
#         top_k=5,
#         query_embedding=embedding,
#     )
    
#     all_results.append(results)
    
#     expected = set(test["expected"])
#     retrieved = [
#         (result["source"], result["chunk_index"])
#         for result in results
#     ]

#     relevant_sources = expected.intersection(retrieved)

#     # Recall@5: fraction of expected sources retrieved.
#     recall = len(relevant_sources) / len(expected)
#     recall_scores.append(recall)

#     # MRR: reciprocal rank of the first relevant result.
#     reciprocal_rank = 0

#     for rank, source in enumerate(retrieved, start=1):
#         if source in expected:
#             reciprocal_rank = 1 / rank
#             break

#     mrr_scores.append(reciprocal_rank)

#     print(
#         f"Test {index:02d} | "
#         f"Recall@5: {recall:.2f} | "
#         f"MRR: {reciprocal_rank:.2f} | "
#         f"Expected: {', '.join(f'{source}#{index + 1}' for source, index in expected)}"
#     )



# average_recall = sum(recall_scores) / len(recall_scores)
# average_mrr = sum(mrr_scores) / len(mrr_scores)



# ABLATION EVALUATION

configurations = [
    {
        "name": "Dense only",
        "use_bm25": False,
        "use_reranking": False,
    },
    {
        "name": "Hybrid (BM25 + RRF)",
        "use_bm25": True,
        "use_reranking": False,
    },
    {
        "name": "Hybrid + GPT reranking",
        "use_bm25": True,
        "use_reranking": True,
    },
]

ablation_results = {}

for config in configurations:

    recall_scores = []
    mrr_scores = []
    current_results = []

    print(f"\n===== {config['name']} =====")

    for index, (test, embedding) in enumerate(
        zip(test_cases, embeddings), start=1
    ):

        results = retrieve_chunks(
            test["question"],
            top_k=5,
            query_embedding=embedding,
            use_bm25=config["use_bm25"],
            use_reranking=config["use_reranking"],
        )

        current_results.append(results)

        expected = set(test["expected"])

        retrieved = [
            (result["source"], result["chunk_index"])
            for result in results
        ]

        relevant_sources = expected.intersection(retrieved)

        recall = len(relevant_sources) / len(expected)
        recall_scores.append(recall)

        reciprocal_rank = 0

        for rank, source in enumerate(retrieved, start=1):
            if source in expected:
                reciprocal_rank = 1 / rank
                break

        mrr_scores.append(reciprocal_rank)

    average_recall = sum(recall_scores) / len(recall_scores)
    average_mrr = sum(mrr_scores) / len(mrr_scores)

    ablation_results[config["name"]] = {
        "recall": average_recall,
        "mrr": average_mrr,
    }

    print(f"Recall@5: {average_recall:.2%}")
    print(f"MRR: {average_mrr:.2f}")

    # Keep final configuration results for faithfulness evaluation
    if config["name"] == "Hybrid + GPT reranking":
        all_results = current_results


print("\n===== ABLATION TABLE =====")
print(f"{'Configuration':<30} {'Recall@5':<12} {'MRR':<10}")

for name, metrics in ablation_results.items():
    print(
        f"{name:<30} "
        f"{metrics['recall']:<12.2%} "
        f"{metrics['mrr']:<10.2f}"
    )
    
    
# FAITHFULNESS EVALUATION

sample_indices = [0, 4, 17, 21, 38]

faithfulness_cases = []

for case_id, index in enumerate(sample_indices, start=1):
    question = test_cases[index]["question"]
    chunks = all_results[index]

    answer = generate_answer(question, chunks)

    evidence = [
        {
            "citation": chunk["citation"],
            "content": chunk["content"]
        }
        for chunk in chunks
    ]

    faithfulness_cases.append({
        "case_id": case_id,
        "question": question,
        "evidence": evidence,
        "answer": answer
    })


# Ask GPT to evaluate the answers
judge_response = get_client().responses.create(
    model=MODEL,
    instructions="""
You are a strict faithfulness evaluator.

For each answer, check whether its factual claims are supported
by the provided retrieved evidence.

Rules:
1. Use only the supplied evidence.
2. Do not use outside knowledge.
3. Check whether citations match the supplied evidence.
4. Mark unsupported factual claims clearly.
5. Do not penalize an answer for omitting information.

Return valid JSON only in this format:

{
  "results": [
    {
      "case_id": 1,
      "faithfulness": "PASS",
      "supported_claims": [],
      "unsupported_claims": [],
      "reason": ""
    }
  ]
}

Use only PASS, PARTIAL, or FAIL.
""",
    input=json.dumps(faithfulness_cases, ensure_ascii=False)
)

judge_results = json.loads(judge_response.output_text)

print("\n===== FAITHFULNESS RESULTS =====")

scores = {
    "PASS": 1,
    "PARTIAL": 0.5,
    "FAIL": 0
}

total_score = 0

for result in judge_results["results"]:
    print(f"\nCase {result['case_id']}: {result['faithfulness']}")
    print("Reason:", result["reason"])
    print("Unsupported claims:", result["unsupported_claims"])

    total_score += scores[result["faithfulness"]]

faithfulness_score = total_score / len(judge_results["results"])

print(f"\nFaithfulness Score: {faithfulness_score:.2%}")


# average_recall = sum(recall_scores) / len(recall_scores)
# average_mrr = sum(mrr_scores) / len(mrr_scores)

print("\n========== GOLDEN SET RESULTS ==========")
print(f"Questions evaluated: {len(test_cases)}")
print(f"Average Recall@5: {average_recall:.2%}")
print(f"Mean Reciprocal Rank: {average_mrr:.2f}")
print("Evaluation completed.")
