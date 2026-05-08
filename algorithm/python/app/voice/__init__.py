from .types import IntentPrediction, LLMAgentResult, MaskEntity, MaskResult, PipelineResult, RouteDecision

__all__ = [
    "IntentPrediction",
    "LLMAgentResult",
    "MaskEntity",
    "MaskResult",
    "PipelineResult",
    "RouteDecision",
    "VoiceAgentPipeline",
]


def __getattr__(name: str):
    if name == "VoiceAgentPipeline":
        from .pipeline import VoiceAgentPipeline

        return VoiceAgentPipeline
    raise AttributeError(name)
