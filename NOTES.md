Challenge 1 -- One Call
Test 1: Memory across separate commands
- desk ask "My name is Ravi" → Desk greeted Ravi.
- desk ask "What is my name?" → "I don't know your name yet."
- Result: Separate desk ask commands do not share conversation
  context.
Test 2: Unknown return policy
- Asked: What is Meridian's return window for opened items?
- Desk said it did not have the return policy and could not confirm
  eligibility or the deadline.
- Result: Desk acknowledged missing information instead of
  inventing a policy.
Test 3: Long question
- Asked for the return procedure for brass valves, steel fittings, and
  industrial pumps.
- Desk gave general steps and stated that it could not confirm
  Meridian's actual policy.
- Latency: 6.25 seconds | Input: 117 tokens | Output:
  406 tokens
- Result: Desk provided general guidance while identifying what it
  did not know.

  
Challenge 2 -- Conversation
Test 1: Consistency of order-line extraction
- Submitted the same five-email extraction prompt three times.
- Each attempt returned the same 8 order lines.
- Missing SKUs, quantities, and units were returned as null.
- Result: The extraction was consistent across all three attempts.
Test 2: Memory after history trimming
- Started a fresh chat and gave Desk the reference code
  MERIDIAN-4827.
- Continued the conversation until the history limit triggered removal
  of older turns.
- Asked for the original reference code.
- Desk replied: Your reference code is MERIDIAN-4827.
- Result: The first message was preserved and the reference code
  was recalled after history trimming.
- Limitation observed: The terminal also reported that the history
  exceeded the token limit when no complete turn could be removed. The
  recorded test did not reach 40 turns.


Challenge 3 -- Structured Outputs

Break It 1: SKU validation against product catalog
- Validated GPT-extracted SKUs against the 200 products in catalog.csv.
- Initially found 12 valid and 3 invalid SKUs out of 15 (80% validity).
- Updated validation to use case-insensitive SKU comparison.
- Final result: 13 valid SKUs and 2 invalid SKUs (86.67% validity).
- Result: Identified an order number mistakenly extracted as a product SKU and a non-existent SKU.