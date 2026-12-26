"""What a chat would cost at paid prices, in rupees. Today we use free plans, so we pay ₹0.

Prices were checked on 26 December 2026; docs/evaluation.md lists the sources. Where they
disagree we use the higher price.
"""

RUPEES_PER_DOLLAR = 93
# Since 1 October 2026 WhatsApp charges for every message a business sends, replies too.
# ₹0.145 plus 18% GST. We leave out the 1,000 free replies a month.
MESSAGE = 0.145 * 1.18
# Dollars per million tokens: input, output
AI_PRICES = {
    "qwen/qwen3.8-27b": (0.80, 4.00),
    "openai/gpt-oss-120b": (0.33, 0.71),
    "gemini-3.5-flash-lite": (0.30, 2.50),
}
HOSTING_A_MONTH = (7 + 25) * RUPEES_PER_DOLLAR  # Render Starter and Supabase Pro
# Our assumption, to be replaced by Dellivery's own figures: ₹25,000 a month for 176 hours,
# and 5 minutes for each chat that the agent passes to a person.
HANDOVER = 25_000 / (176 * 60) * 5


def ai_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    # An unknown model gets the highest price, so that we never look cheaper than we are.
    price_in, price_out = AI_PRICES.get(model, max(AI_PRICES.values()))
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000 * RUPEES_PER_DOLLAR
