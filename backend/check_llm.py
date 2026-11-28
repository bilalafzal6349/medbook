"""Check that the Claude key in backend/.env works, with one tiny request (costs about $0.0001).

    python check_llm.py
"""
import local_env  # noqa: F401  (loads backend/.env first)
import sys

from llm_agent import SETUP_HELP, AnthropicProvider, llm_configured

PRICE_IN, PRICE_OUT = 0.10, 0.50   # USD per 1M tokens, Claude Haiku 5.5


def main():
    if not llm_configured():
        sys.exit(SETUP_HELP)
    import anthropic
    p = AnthropicProvider()
    print(f"model: {p.model}   key loaded from: {'backend/.env' if 'ANTHROPIC_API_KEY' in local_env.LOADED else 'shell'}")
    try:
        r = p.client.messages.create(model=p.model, max_tokens=300, output_config={"effort": "low"},
                                     messages=[{"role": "user", "content": "Reply with one word in Roman Urdu: salam"}])
    except anthropic.AuthenticationError:
        sys.exit("Key rejected (401). Copy it again from console.anthropic.com > API keys into backend/.env.")
    except anthropic.PermissionDeniedError as e:
        sys.exit(f"Key has no access to {p.model} (403): {e.message}")
    except anthropic.NotFoundError:
        sys.exit(f"Model {p.model} not found (404). Check MEDBOOK_LLM_MODEL in backend/.env.")
    except anthropic.RateLimitError:
        sys.exit("Rate limited (429). Wait a minute and try again.")
    except anthropic.BadRequestError as e:
        sys.exit(f"Request refused (400): {e.message}\n(\"credit balance is too low\" means add credit in the Console.)")
    except anthropic.APIConnectionError:
        sys.exit("Could not reach api.anthropic.com. Check the internet connection or proxy.")
    text = "".join(b.text for b in r.content if b.type == "text").strip()
    u = r.usage
    cost = (u.input_tokens * PRICE_IN + u.output_tokens * PRICE_OUT) / 1e6
    print(f"OK. Claude said: {text!r}")
    print(f"tokens: {u.input_tokens} in / {u.output_tokens} out   cost: ${cost:.5f}")


if __name__ == "__main__":
    main()
