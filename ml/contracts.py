"""Shared data contract. Every ML module and the web app use these types.
Do not remove fields; new optional fields are additive only.
OWNER: Role 1.
"""
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict, Any


@dataclass
class PhonemeResult:
    expected: Optional[str]        # None = extra sound spoken
    spoken: Optional[str]          # None = sound missing
    correct: bool
    confidence: Optional[float] = None  # Numeric acoustic confidence (internal/logs/bench)
    unsure: bool = False                # Kept False in decisive scoring; retained for contract safety


@dataclass
class WordResult:
    word: str
    score: float                   # 0-100
    phonemes: List[PhonemeResult] = field(default_factory=list)


@dataclass
class AssessmentResult:
    language: str
    target_text: str
    overall_score: float           # 0-100
    words: List[WordResult] = field(default_factory=list)
    feedback: List[str] = field(default_factory=list)
    timing: Dict[str, float] = field(default_factory=dict)
    audio_quality: Dict[str, Any] = field(default_factory=dict)
    heard_text: str = ""
    heard_match: Optional[bool] = None
    scoring_method: str = "sequence_matcher"
    accent_mode: str = "standard"
    matched_variety: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
