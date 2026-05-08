from __future__ import annotations

import hashlib
import re
from typing import Dict, List, Optional

from app.agent.privacy import PrivacyGuard
from app.agent.store import AgentStore


RELATION_PATTERNS = [
    ("daughter", re.compile(r"(?:我)?女儿([一-鿿]{2,4})")),
    ("son", re.compile(r"(?:我)?儿子([一-鿿]{2,4})")),
    ("spouse", re.compile(r"(?:我)?(?:老伴|爱人|丈夫|妻子)([一-鿿]{2,4})")),
]


class ProfileExtractor:
    def __init__(self, store: AgentStore, privacy: PrivacyGuard) -> None:
        self.store = store
        self.privacy = privacy

    def extract_and_store(self, text: str, *, user_id: int = 1) -> List[Dict[str, str]]:
        facts: List[Dict[str, str]] = []
        facts.extend(self._extract_family_relations(text, user_id=user_id))
        facts.extend(self._extract_medication(text, user_id=user_id))
        return facts

    def _user_entity(self, user_id: int) -> int:
        return self.store.upsert_entity(
            user_id=user_id,
            entity_type="user",
            canonical_name="self",
            stable_alias="USER",
            privacy_level="private",
        )

    def _extract_family_relations(self, text: str, *, user_id: int) -> List[Dict[str, str]]:
        facts: List[Dict[str, str]] = []
        user_entity_id = self._user_entity(user_id)
        for relation, pattern in RELATION_PATTERNS:
            for match in pattern.finditer(text):
                name = match.group(1).strip()
                masked = self.privacy.mask_for_cloud(name, user_id=user_id)
                alias = next(iter(masked.mask_map.keys()), None)
                if alias is None:
                    alias = self.store.get_or_create_alias(user_id, "name", name, "PERSON")
                person_id = self.store.upsert_entity(
                    user_id=user_id,
                    entity_type="person",
                    canonical_name=name,
                    stable_alias=alias,
                    privacy_level="private",
                    metadata={"relation": relation},
                )
                self.store.add_entity_mention(entity_id=person_id, mention=name)
                self.store.add_entity_mention(entity_id=person_id, mention=self._relation_mention(relation))
                self.store.add_relation(
                    user_id=user_id,
                    subject_id=person_id,
                    predicate=f"{relation}_of",
                    object_id=user_entity_id,
                    confidence=0.96,
                )
                facts.append({"type": "person_relation", "name": name, "alias": alias, "relation": relation})
        return facts

    def _extract_medication(self, text: str, *, user_id: int) -> List[Dict[str, str]]:
        facts: List[Dict[str, str]] = []
        user_entity_id = self._user_entity(user_id)
        for match in re.finditer(r"([\u4e00-\u9fffA-Za-z0-9]{2,16}药)", text):
            medication = match.group(1)
            if medication in {"吃药", "用药", "买药", "拿药"}:
                continue
            med_id = self.store.upsert_entity(
                user_id=user_id,
                entity_type="medication",
                canonical_name=medication,
                stable_alias=f"MEDICATION_{self._stable_short_id(medication)}",
                privacy_level="private",
            )
            self.store.add_entity_mention(entity_id=med_id, mention=medication)
            self.store.add_relation(
                user_id=user_id,
                subject_id=user_entity_id,
                predicate="takes_medication",
                object_id=med_id,
                confidence=0.82,
            )
            facts.append({"type": "medication", "name": medication})
        return facts

    @staticmethod
    def _relation_mention(relation: str) -> str:
        return {
            "daughter": "我女儿",
            "son": "我儿子",
            "spouse": "我老伴",
        }.get(relation, relation)

    @staticmethod
    def _stable_short_id(value: str) -> str:
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
        return str(int(digest[:8], 16) % 10000)
