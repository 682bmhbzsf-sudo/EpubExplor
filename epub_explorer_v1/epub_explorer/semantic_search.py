"""Interface de préparation pour la recherche sémantique locale (reportée après V1).

Aucune fonctionnalité sémantique n'est simulée en V1 et aucun modèle n'est
téléchargé automatiquement. Cette couche définit uniquement le contrat logiciel
permettant d'intégrer ultérieurement des embeddings locaux (par exemple via
sentence-transformers + index vectoriel local FAISS/sqlite-vec) sans modifier
le moteur de recherche plein texte FTS5.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Optional


class SemanticSearchUnavailableError(RuntimeError):
    """Levée lorsqu'une recherche sémantique est demandée sans moteur configuré."""


@dataclass
class SemanticResult:
    book_id: int
    chapter_id: int
    score: float
    excerpt: str


class SemanticSearchBackend(ABC):
    """Contrat commun pour un futur moteur sémantique local."""

    @abstractmethod
    def is_available(self) -> bool:
        """Indique si un modèle local et son index vectoriel sont prêts."""

    @abstractmethod
    def status_description(self) -> str:
        """Explique l'état courant du module sémantique à l'utilisateur."""

    @abstractmethod
    def index_chapter(self, book_id: int, chapter_id: int, text: str) -> None:
        """Calcule et stocke l'embedding local d'un chapitre."""

    @abstractmethod
    def search(self, query: str, top_k: int = 20, book_id: Optional[int] = None) -> List[SemanticResult]:
        """Recherche par proximité sémantique locale."""


class DisabledSemanticSearchBackend(SemanticSearchBackend):
    """Implémentation V1 honnête : signale explicitement que le moteur est désactivé."""

    def is_available(self) -> bool:
        return False

    def status_description(self) -> str:
        return (
            "Module sémantique non activé dans la V1. Architecture prête pour "
            "brancher ultérieurement sentence-transformers et un index vectoriel local "
            "(aucun téléchargement automatique)."
        )

    def index_chapter(self, book_id: int, chapter_id: int, text: str) -> None:
        raise SemanticSearchUnavailableError(self.status_description())

    def search(self, query: str, top_k: int = 20, book_id: Optional[int] = None) -> List[SemanticResult]:
        raise SemanticSearchUnavailableError(self.status_description())
