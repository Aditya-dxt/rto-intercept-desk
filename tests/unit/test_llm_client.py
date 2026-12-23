from app.agent.cost import compute_llm_cost_inr
from app.agent.llm import FakeLLMClient, build_llm_client
from app.config import Settings


def test_build_llm_client_falls_back_to_fake_when_key_empty() -> None:
    client = build_llm_client(Settings(llm_provider="gemini", llm_api_key=""))
    assert isinstance(client, FakeLLMClient)


def test_cost_calculation_stays_well_under_ten_rupees() -> None:
    cost = compute_llm_cost_inr("gemini-2.0-flash", tokens_in=500, tokens_out=150)
    assert 0.0 < cost < 0.05
