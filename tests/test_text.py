from app.core.text import light_stem, normalize, normalize_with_map, redact_pii, tokenize


def test_normalize_removes_accents_and_lowercases():
    assert normalize("Programação em INGLÊS") == "programacao em ingles"


def test_tokenize_removes_stopwords_and_keeps_tech_terms():
    tokens = tokenize("Experiência com C++, C# e Node.js para os projetos")
    assert "c++" in tokens
    assert "c#" in tokens
    assert "node.js" in tokens
    assert "com" not in tokens and "para" not in tokens
    assert "projeto" in tokens  # plural reduzido pelo stem


def test_light_stem_only_affects_long_plurals():
    assert light_stem("projetos") == "projeto"
    assert light_stem("aws") == "aws"
    assert light_stem("processos") == "processo"
    assert light_stem("access") == "access"
    assert light_stem("node.js") == "node.js"


def test_redact_pii_masks_email_phone_and_cpf():
    text = "Contato: ana@email.com, (83) 99999-0000, CPF 123.456.789-09. Python e SQL."
    redacted = redact_pii(text)
    assert "ana@email.com" not in redacted
    assert "99999-0000" not in redacted
    assert "123.456.789-09" not in redacted
    assert "[EMAIL]" in redacted and "[TELEFONE]" in redacted and "[CPF]" in redacted
    assert "Python e SQL" in redacted


def test_normalize_with_map_keeps_original_positions():
    text = "Ação: Inglês"
    normalized, index = normalize_with_map(text)
    assert normalized == "acao: ingles"
    start = normalized.index("ingles")
    assert text[index[start] : index[start + len("ingles") - 1] + 1] == "Inglês"
