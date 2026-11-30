import pytest

from app.core.skills import SkillExtractor


def names(extractor, text: str) -> set[str]:
    return {s.name for s in extractor.extract(text)}


def test_catalog_loads(extractor):
    assert extractor.size >= 80


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Sei Python e FastAPI", {"Python", "FastAPI"}),
        ("Projetos em C++ e C#", {"C++", "C#"}),
        ("Back-end com Node.js e Express", {"Node.js", "Express"}),
        ("Banco PostgreSQL (Postgres)", {"PostgreSQL"}),
        ("Inglês avançado", {"Inglês"}),
        ("Construí APIs RESTful", {"APIs REST"}),
        ("Arquitetura de microsserviços", {"Microsserviços"}),
        ("Uso de embeddings com pgvector", {"Embeddings e bancos vetoriais"}),
    ],
)
def test_extracts_expected_skills(extractor, text, expected):
    assert expected <= names(extractor, text)


@pytest.mark.parametrize(
    ("text", "not_expected"),
    [
        ("Banco NoSQL", "SQL"),  # "sql" dentro de "nosql" não conta
        ("Domino JavaScript", "Java"),  # "java" dentro de "javascript" não conta
        ("Linguagem C# no back-end", "C"),  # C# não é C
        ("Funções lambda em Python", "AWS"),  # "lambda" sozinho não é AWS
        ("Uso o HTML semântico", "Machine Learning"),  # "ml" dentro de "html"
    ],
)
def test_avoids_false_positives(extractor, text, not_expected):
    assert not_expected not in names(extractor, text)


def test_custom_catalog():
    extractor = SkillExtractor([{"name": "Cobol", "category": "Legado", "aliases": ["cobol"]}])
    assert {s.name for s in extractor.extract("Mantenho sistemas em COBOL")} == {"Cobol"}


def test_implied_skills(extractor):
    found = names(extractor, "Projetos com FastAPI e PostgreSQL")
    assert {"FastAPI", "Python", "PostgreSQL", "SQL"} <= found


def test_implied_skills_do_not_go_backwards(extractor):
    assert "PostgreSQL" not in names(extractor, "Sei SQL")


def test_implies_with_unknown_target_fails_fast():
    import pytest

    with pytest.raises(KeyError):
        SkillExtractor([{"name": "A", "category": "X", "aliases": ["a"], "implies": ["Inexistente"]}])


def test_find_spans_maps_to_original_text_with_accents(extractor):
    text = "Requisitos: Inglês, Node.js e C# (ação rápida)"
    found = {text[s.start : s.end]: s.skill.name for s in extractor.find_spans(text)}
    assert found == {"Inglês": "Inglês", "Node.js": "Node.js", "C#": "C#"}


def test_find_spans_keeps_longest_overlap(extractor):
    spans = extractor.find_spans("Back-end com node.js")
    assert [(s.skill.name) for s in spans] == ["Node.js"]  # sem o "js" de JavaScript por dentro


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("App em Flutter com Firebase", {"Flutter", "Dart", "Firebase"}),
        ("Automação de testes com Cypress e Postman", {"Cypress", "Testes de API"}),
        ("Pipelines com Airflow e dbt", {"Airflow", "dbt"}),
        ("Monitoramento com Grafana e Prometheus", {"Observabilidade"}),
    ],
)
def test_new_areas(extractor, text, expected):
    assert expected <= names(extractor, text)


def test_rails_word_alone_is_not_ruby_on_rails(extractor):
    assert "Ruby on Rails" not in names(extractor, "Trabalho com trilhos (rails) ferroviários")


def test_react_native_is_not_also_react():
    found = {s.name for s in SkillExtractor.from_file().extract("Requisitos: React Native e Flutter")}
    assert "React Native" in found
    assert "React" not in found
