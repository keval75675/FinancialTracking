import re

class InvestmentMatcher:

    REMOVE_WORDS = {
        "LIMITED",
        "LTD",
        "INC",
        "DIRECT",
        "REGULAR",
        "GROWTH",
        "PLAN",
    }

    @staticmethod
    def normalize(text: str | None) -> str:
        if not text:
            return ""
        text = text.upper().strip()
        text = re.sub(r"[.,()\-_/]", " ", text)
        text = re.sub(r"\s+", " ", text)
        words = []
        for word in text.split():
            if word in InvestmentMatcher.REMOVE_WORDS:
                continue
            words.append(word)

        return " ".join(words)