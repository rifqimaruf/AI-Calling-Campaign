import argparse
import json
import sys
from pathlib import Path

import httpx

from app.config import RetellReadSettings
from app.providers.base import ProviderReadError, VoiceProviderReader
from app.providers.retell import RetellReader
from campaigns.mortgage_refinancing.extraction import summarize_analysis

ROOT = Path(__file__).resolve().parents[1]


def inspect_call(provider: VoiceProviderReader, settings: RetellReadSettings) -> dict[str, object]:
    call = provider.get_call(settings.call_id)
    if call.agent_id != settings.agent_id:
        raise ProviderReadError("The historical call belongs to a different agent.")
    if not call.ended:
        raise ProviderReadError("Choose a historical call with Retell status ended.")
    return {"channel": call.channel, **summarize_analysis(call.analysis)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Read an existing Retell agent and ended call.")
    parser.add_argument(
        "--export-agent", action="store_true",
        help="Save raw agent and LLM configuration to private/retell-agent.json.",
    )
    args = parser.parse_args()
    try:
        settings = RetellReadSettings.load(ROOT / ".env")
        with httpx.Client(timeout=15.0) as client:
            provider = RetellReader(settings.api_key, client)
            agent = provider.get_agent(settings.agent_id)
            report = inspect_call(provider, settings)
            if args.export_agent:
                engine = provider.get_single_prompt_engine(agent)
                destination = ROOT / "private" / "retell-agent.json"
                destination.parent.mkdir(exist_ok=True)
                snapshot = json.dumps({"agent": agent, "response_engine": engine}, ensure_ascii=False, indent=2)
                with destination.open("x", encoding="utf-8") as output:
                    output.write(snapshot + "\n")
    except (ValueError, ProviderReadError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except FileExistsError:
        print("Private export already exists. Move it before exporting again.", file=sys.stderr)
        return 1
    except OSError:
        print("Unable to read local settings or write the private export.", file=sys.stderr)
        return 1

    version = agent.get("version")
    print(json.dumps({
        "agent_retrieved": True,
        "agent_version": version if type(version) is int else None,
        "agent_exported": args.export_agent,
        "historical_call": report,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
