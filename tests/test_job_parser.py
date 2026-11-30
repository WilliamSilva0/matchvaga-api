from app.core.job_parser import Importance, detect_seniority, parse_requirements


def as_dict(requirements):
    return {r.skill.name: r.importance for r in requirements}


def test_sections_define_importance(extractor):
    job = """Vaga Back-end
Requisitos:
- Python
- SQL
Diferenciais:
- Docker
Benefícios:
- Curso de inglês
"""
    reqs = as_dict(parse_requirements(job, extractor))
    assert reqs["Python"] is Importance.REQUIRED
    assert reqs["SQL"] is Importance.REQUIRED
    assert reqs["Docker"] is Importance.NICE_TO_HAVE
    assert "Inglês" not in reqs  # estava em Benefícios


def test_inline_differential_in_required_section(extractor):
    job = "Requisitos\n- Python\n- Conhecimento em Kubernetes será um diferencial\n"
    reqs = as_dict(parse_requirements(job, extractor))
    assert reqs["Python"] is Importance.REQUIRED
    assert reqs["Kubernetes"] is Importance.NICE_TO_HAVE


def test_header_with_inline_skills(extractor):
    reqs = as_dict(parse_requirements("Requisitos: Java e Spring Boot\nDiferenciais: AWS", extractor))
    assert reqs["Java"] is Importance.REQUIRED
    assert reqs["Spring Boot"] is Importance.REQUIRED
    assert reqs["AWS"] is Importance.NICE_TO_HAVE


def test_short_sentence_with_skill_is_not_a_header(extractor):
    job = "Diferenciais\n- Docker\nPython é requisito\n"
    reqs = as_dict(parse_requirements(job, extractor))
    # "Python é requisito" é conteúdo dentro de Diferenciais, não um novo título
    assert reqs["Docker"] is Importance.NICE_TO_HAVE
    assert "Python" in reqs


def test_job_without_sections_treats_everything_as_required(extractor):
    reqs = as_dict(parse_requirements("Procuramos dev com Python, Django e PostgreSQL.", extractor))
    assert set(reqs.values()) == {Importance.REQUIRED}


def test_highest_importance_wins(extractor):
    job = "Requisitos:\n- Python\nDiferenciais:\n- Python avançado\n"
    assert as_dict(parse_requirements(job, extractor))["Python"] is Importance.REQUIRED


def test_detect_seniority():
    assert detect_seniority("Estágio em Desenvolvimento") == "estagio"
    assert detect_seniority("Desenvolvedor(a) Júnior Python") == "junior"
    assert detect_seniority("Dev Pleno — reporta ao Tech Lead sênior") == "pleno"
    assert detect_seniority("Vaga de desenvolvimento") is None
