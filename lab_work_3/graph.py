"""Построение графа связей между статьями (HTML и DOT)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from pyvis.network import Network

from config import MIN_GRAPH_NODES
from models.article import Article
from utils import normalize_title


class GraphError(Exception):
    """Ошибка при построении графа."""


def _escape(value: str) -> str:
    """Экранирование строки для DOT."""

    return str(value).replace("\\", "\\\\").replace('"', '\\"')


@dataclass
class GraphStats:
    nodes: int
    edges: int
    isolated: list[str] = field(default_factory=list)
    required: int = MIN_GRAPH_NODES

    @property
    def meets_requirement(self) -> bool:
        return self.nodes >= self.required

    def to_dict(self) -> dict:
        return {
            "nodes": self.nodes,
            "edges": self.edges,
            "isolated": list(self.isolated),
            "required": self.required,
            "meets_requirement": self.meets_requirement,
        }


class ArticleGraph:
    """Ориентированный граф статей.

    Узлы и рёбра хранятся в одном месте и используются и для HTML,
    и для DOT — поэтому оба файла всегда согласованы.
    """

    def __init__(self, cdn_resources: str = "in_line"):
        self.network = Network(
            height="800px",
            width="100%",
            directed=True,
            bgcolor="#ffffff",
            font_color="#222222",
            cdn_resources=cdn_resources,
        )

        self.network.barnes_hut(
            gravity=-30000,
            central_gravity=0.3,
            spring_length=150,
            spring_strength=0.04,
            damping=0.09,
        )

        # ключ нормализации -> отображаемое название
        self.nodes: dict[str, str] = {}
        self.edges: set[tuple[str, str]] = set()
        self._adjacency: dict[str, set[str]] = {}

    def add_articles(self, articles: list[Article]) -> None:
        """Добавляет статьи как узлы и ссылки между ними как рёбра."""

        if not articles:
            raise GraphError("Список статей пуст.")

        by_key: dict[str, Article] = {}

        for article in articles:
            key = normalize_title(article.title)

            if key and key not in by_key:
                by_key[key] = article

        for key, article in by_key.items():
            if key in self.nodes:
                continue

            self.nodes[key] = article.title
            self._adjacency.setdefault(article.title, set())

            self.network.add_node(
                article.title,
                label=article.title,
                title=(
                    f"<b>{article.title}</b><br>"
                    f"Язык: {article.language}<br>"
                    f"Ссылка: {article.url}"
                ),
                url=article.url,
                shape="dot",
                size=20,
                color={
                    "background": "#4A90E2",
                    "border": "#245580",
                    "highlight": {
                        "background": "#F5A623",
                        "border": "#C47F0A",
                    },
                },
            )

        for key, article in by_key.items():
            source = article.title

            for link in article.links:
                target_key = normalize_title(link)

                if target_key == key or target_key not in by_key:
                    continue

                target = by_key[target_key].title
                edge = (source, target)

                if edge in self.edges:
                    continue

                self.edges.add(edge)
                self.network.add_edge(
                    source, target, arrows="to", color="#999999"
                )
                self._adjacency.setdefault(source, set()).add(target)
                self._adjacency.setdefault(target, set()).add(source)

    def stats(self) -> GraphStats:
        isolated = [
            title
            for title in self.nodes.values()
            if not self._adjacency.get(title)
        ]

        return GraphStats(
            nodes=len(self.nodes),
            edges=len(self.edges),
            isolated=sorted(isolated),
        )

    def as_dict(self) -> dict:
        """Представление графа для единого JSON."""

        return {
            "nodes": list(self.nodes.values()),
            "edges": [[source, target] for source, target in sorted(self.edges)],
        }

    def save_html(self, filepath: str | Path) -> None:
        path = Path(filepath)

        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # generate_html возвращает готовый HTML, а запись делаем сами:
            # так кодировка всегда UTF-8, независимо от локали Windows.
            html = self.network.generate_html()
            path.write_text(html, encoding="utf-8")
        except (OSError, ValueError, TypeError) as error:
            raise GraphError(
                f"Не удалось сохранить HTML-граф: {error}"
            ) from error

    def save_dot(self, filepath: str | Path) -> None:
        path = Path(filepath)

        try:
            path.parent.mkdir(parents=True, exist_ok=True)

            lines = [
                "digraph WikimediaGraph {",
                '    rankdir="LR";',
                "    node [shape=box, style=rounded];",
                "",
            ]

            for title in self.nodes.values():
                lines.append(f'    "{_escape(title)}";')

            lines.append("")

            for source, target in sorted(self.edges):
                lines.append(
                    f'    "{_escape(source)}" -> "{_escape(target)}";'
                )

            lines.append("}")
            lines.append("")

            path.write_text("\n".join(lines), encoding="utf-8")
        except OSError as error:
            raise GraphError(
                f"Не удалось сохранить DOT-граф: {error}"
            ) from error


def build_graph(
    articles: list[Article],
    base_dir: str | Path = "output",
) -> tuple[GraphStats, dict]:
    """Строит HTML- и DOT-граф в каталоге ``base_dir``."""

    base = Path(base_dir)
    graph = ArticleGraph()
    graph.add_articles(articles)

    graph.save_html(base / "graph.html")
    graph.save_dot(base / "graph.dot")

    stats = graph.stats()

    print("\n" + "=" * 40)
    print("РЕЗУЛЬТАТ ПОСТРОЕНИЯ ГРАФА")
    print("=" * 40)
    print(f"Количество узлов: {stats.nodes}")
    print(f"Количество связей: {stats.edges}")

    if stats.isolated:
        print(
            f"Изолированные узлы ({len(stats.isolated)}): "
            + ", ".join(stats.isolated)
        )

    if stats.meets_requirement:
        print(
            f"[УСПЕХ] В графе {stats.nodes} узлов — "
            f"требование минимум {stats.required} выполнено."
        )
    else:
        print(
            f"[ПРЕДУПРЕЖДЕНИЕ] В графе {stats.nodes} узлов, "
            f"а для выполнения задания нужно минимум {stats.required}."
        )

    return stats, graph.as_dict()
