"""System registry: every evaluated system is built here from a SystemConfig."""

from __future__ import annotations

from app.rg_eval.llm import ChatModel
from app.rg_eval.systems.base import System, SystemConfig

MODEL_SYSTEMS = ("b-lc", "b-itemwise", "b-rag", "b-agent")
RULE_SYSTEMS = ("b-rules",)
REGBRIDGE_SYSTEMS = (
    "regbridge",
    "regbridge-no-graph",
    "regbridge-no-rules",
    "regbridge-no-semantic",
    "regbridge-no-abstention",
)
ALL_SYSTEMS = MODEL_SYSTEMS + RULE_SYSTEMS + REGBRIDGE_SYSTEMS
BASELINES = MODEL_SYSTEMS + RULE_SYSTEMS

# The one mapping from internal system_id to the name shown in every table, figure and report.
DISPLAY_NAMES: dict[str, str] = {
    "b-lc": "Long-Context",
    "b-itemwise": "ItemWise",
    "b-rag": "RAG",
    "b-agent": "Agent",
    "b-rules": "Rules-only",
    "b-graphrag": "GraphRAG",
    "regbridge": "RegBridge",
    "regbridge-no-graph": "RegBridge w/o graph",
    "regbridge-no-rules": "RegBridge w/o rules",
    "regbridge-no-semantic": "RegBridge w/o semantic check",
    "regbridge-no-abstention": "RegBridge w/o abstention",
}


def display_name(system_id: str) -> str:
    return DISPLAY_NAMES.get(system_id, system_id)


def needs_model(system_id: str) -> bool:
    return system_id in MODEL_SYSTEMS or system_id in REGBRIDGE_SYSTEMS


def build_system(
    config: SystemConfig, model: ChatModel | None, *, retrieval_backend: str = "local"
) -> System:
    sid = config.system_id
    if needs_model(sid) and model is None and sid not in ("regbridge-no-semantic",):
        raise ValueError(f"{sid} needs a model profile")
    if sid == "b-lc":
        from app.rg_eval.systems.llm_baselines import LongContextBaseline

        assert model is not None
        return LongContextBaseline(config, model)
    if sid == "b-itemwise":
        from app.rg_eval.systems.llm_baselines import ItemWiseBaseline

        assert model is not None
        return ItemWiseBaseline(config, model)
    if sid == "b-rag":
        from app.rg_eval.retrieval import build_retrieval_backends
        from app.rg_eval.systems.rag import RAGBaseline

        assert model is not None
        embedder, reranker = build_retrieval_backends(retrieval_backend)
        config.extra.setdefault("embedder", embedder.name)
        config.extra.setdefault("reranker", reranker.name if reranker else None)
        return RAGBaseline(config, model, embedder, reranker)
    if sid == "b-agent":
        from app.rg_eval.systems.agent import AgentBaseline

        assert model is not None
        return AgentBaseline(config, model)
    if sid == "b-rules":
        from app.rg_eval.systems.rules import RulesBaseline

        return RulesBaseline(config)
    if sid in REGBRIDGE_SYSTEMS:
        from app.rg_eval.systems.regbridge import RegBridgeSystem

        return RegBridgeSystem(config, model)
    raise ValueError(f"unknown system {sid!r}; known: {', '.join(ALL_SYSTEMS)}")
