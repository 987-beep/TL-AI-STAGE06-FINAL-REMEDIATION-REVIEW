"""Unified MultimodalContextService delivering sanitized Voice + Vision context into CentralBrain."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from src.brain.central_brain import CentralBrain
from src.integrations.online_providers import CloudConsent
from src.vision.pipeline import VisionFrameResult
from src.voice.speaker import SpeakerMatchResult
from src.voice.stt import STTResult


@dataclass(frozen=True)
class MultimodalObservation:
    """Typed multimodal input bundle. Never substitutes for session authentication."""

    authenticated_user_id: str
    conversation_id: str
    text_input: Optional[str] = None
    stt_result: Optional[STTResult] = None
    speaker_estimate: Optional[SpeakerMatchResult] = None
    vision_frame: Optional[VisionFrameResult] = None
    timestamp: float = field(default_factory=time.time)
    source: str = "multimodal_service"


class MultimodalContextService:
    """Delivers sanitized, confidence-aware multimodal context into CentralBrain reasoning."""

    def __init__(self, brain: CentralBrain) -> None:
        self.brain = brain

    @staticmethod
    def build_privacy_filtered_context(obs: MultimodalObservation) -> tuple[str, List[str]]:
        """Builds structured non-biometric scene/speaker context for CentralBrain."""
        scene_notes: List[str] = []
        if obs.stt_result is not None:
            scene_notes.append(
                f"speech_input(lang={obs.stt_result.language}, engine={obs.stt_result.engine}, "
                f"degraded_local={obs.stt_result.degraded_local})"
            )

        if obs.vision_frame is not None:
            matched_users = [
                f.recognized_user_id
                for f in obs.vision_frame.faces
                if f.identity_status == "matched" and f.recognized_user_id
            ]
            unknown_cnt = sum(1 for f in obs.vision_frame.faces if f.identity_status != "matched")
            scene_notes.append(
                f"vision_scene(visible_faces={obs.vision_frame.face_count}, "
                f"consented_recognized_users={matched_users}, "
                f"unknown_or_uncertain_faces={unknown_cnt}, "
                f"low_light={obs.vision_frame.low_light})"
            )
            for f in obs.vision_frame.faces:
                if f.expression_cues:
                    scene_notes.append(
                        f"observational_cues({f.track_id}, status={f.identity_status}, cues={f.expression_cues})"
                    )

        if obs.speaker_estimate is not None:
            scene_notes.append(
                f"speaker_estimate(candidate={obs.speaker_estimate.speaker_id}, "
                f"status={obs.speaker_estimate.status}, sim={obs.speaker_estimate.similarity}, "
                f"is_authentication=False)"
            )

        if not scene_notes:
            return "", []

        context_block = (
            "[Temporary Multimodal Context — Observational Only; Not Authentication; Do Not Store as Permanent Memory]\n"
            f"authenticated_user_id={obs.authenticated_user_id}; source={obs.source}; ts={round(obs.timestamp, 3)}\n"
            + "\n".join(f"- {note}" for note in scene_notes)
        )
        return context_block, scene_notes

    def process_observation(
        self,
        obs: MultimodalObservation,
        cloud_consent: Optional[CloudConsent] = None,
        available_override_gib: Optional[float] = None,
    ) -> Dict[str, Any]:
        user_text = (obs.text_input or (obs.stt_result.text if obs.stt_result else "") or "").strip()
        if not user_text:
            raise ValueError("MultimodalObservation requires non-empty text_input or stt_result.text")

        context_block, scene_notes = self.build_privacy_filtered_context(obs)
        lang = (
            obs.stt_result.language
            if obs.stt_result and obs.stt_result.language in ("en", "hi", "hinglish")
            else None
        )

        # Pass structured privacy-filtered context into CentralBrain local reasoning;
        # CloudConsent path inside CentralBrain still sends only user_text when explicitly approved.
        brain_out = self.brain.submit_message(
            user_id=obs.authenticated_user_id,
            conversation_id=obs.conversation_id,
            message=user_text,
            language=lang,
            cloud_consent=cloud_consent,
            available_override_gib=available_override_gib,
            multimodal_context=context_block or None,
        )
        return {
            **brain_out,
            "multimodal_metadata": {
                "timestamp": obs.timestamp,
                "source": obs.source,
                "scene_summary_local_only": scene_notes,
                "context_sent_to_brain": bool(context_block),
                "speaker_used_as_auth": False,
                "face_used_as_auth": False,
            },
        }
