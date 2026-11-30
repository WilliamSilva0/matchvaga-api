"""Funções de pré-processamento de texto (a primeira etapa de qualquer pipeline de NLP).

Tudo aqui é Python puro, sem bibliotecas externas, para que cada passo seja fácil
de entender e testar.
"""

from __future__ import annotations

import re
import unicodedata

# Palavras muito comuns que não ajudam a diferenciar um texto de outro.
# Lista curta e intencional (português + inglês), focada em currículos e vagas.
STOPWORDS: frozenset[str] = frozenset(
    """
    a o as os um uma uns umas de do da dos das no na nos nas em por para pra com sem
    e ou mas que se ao aos pelo pela pelos pelas este esta estes estas esse essa
    isso isto aquele aquela seu sua seus suas nosso nossa nossos nossas meu minha
    ser estar ter haver como mais menos muito muita muitos muitas ja tambem
    sobre entre ate quando onde qual quais cada todo toda todos todas outro outra
    vaga vagas empresa time equipe experiencia conhecimento conhecimentos area anos ano
    the and or of to in on for with an is are be as at by from this that you your we our
    will have has it its experience knowledge years year team company
    """.split()
)

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9+#.]*[a-z0-9+#]|[a-z0-9]")

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_CPF_RE = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
_PHONE_RE = re.compile(r"(?:\+?55\s?)?\(?\d{2}\)?\s?9?\d{4}[-\s]?\d{4}\b")


def normalize(text: str) -> str:
    """Converte para minúsculas e remove acentos ("Programação" -> "programacao").

    Isso permite comparar "Inglês" e "ingles" como a mesma palavra.
    """
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize_with_map(text: str) -> tuple[str, list[int]]:
    """Normaliza como `normalize`, guardando de qual caractere original veio cada caractere.

    Necessário para marcar trechos no texto ORIGINAL (com acentos) a partir de
    buscas feitas no texto normalizado.
    """
    chars: list[str] = []
    index: list[int] = []
    for position, char in enumerate(text):
        for normalized_char in normalize(char):
            chars.append(normalized_char)
            index.append(position)
    return "".join(chars), index


def light_stem(token: str) -> str:
    """Stemming bem simples: remove o 's' do plural em palavras longas.

    "projetos" e "projeto" passam a contar como o mesmo termo. Um stemmer
    completo (ex.: RSLP) seria mais preciso, mas este é previsível e explicável.
    """
    # Só palavras alfabéticas: termos técnicos como "node.js" ficam intactos.
    if token.isalpha() and len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    """Quebra o texto em termos relevantes: normaliza, separa, remove stopwords e aplica stem."""
    tokens = _TOKEN_RE.findall(normalize(text))
    return [light_stem(t) for t in tokens if t not in STOPWORDS and len(t) > 1]


def word_count(text: str) -> int:
    return len(text.split())


def redact_pii(text: str) -> str:
    """Mascara dados pessoais (e-mail, CPF e telefone) antes de enviar texto a serviços externos.

    Currículos têm dados pessoais protegidos pela LGPD; um LLM de terceiros não
    precisa deles para avaliar habilidades técnicas.
    """
    text = _EMAIL_RE.sub("[EMAIL]", text)
    text = _CPF_RE.sub("[CPF]", text)
    return _PHONE_RE.sub("[TELEFONE]", text)
