import re

def normalize_description(desc):

    if not desc:
        return ""

    desc = desc.lower()
    desc = re.sub(
        r'[^a-z0-9 ]',
        ' ',
        desc
    )
    desc = re.sub(
        r'\s+',
        ' ',
        desc
    )
    return desc.strip()

import re

def extract_merchant(description):

    text = normalize_description(
        description
    )
    words = text.split()

    stop_words = {
        "upi",
        "txn",
        "payment",
        "transfer",
        "debit",
        "credit",
        "bank",
        "to",
        "from"
    }

    merchant_words = [
        w
        for w in words
        if w not in stop_words
    ]

    return " ".join(
        merchant_words[:3]
    )

def prepare_subcategories(
    subcategories
):
    prepared = []
    for sub in subcategories:
        keywords = []
        if sub.keywords:
            keywords = [
                x.strip().lower()
                for x in
                sub.keywords.split(",")
            ]
        prepared.append({
            "id": sub.id,
            "category_id":
                sub.category_id,
            "type_id":
                sub.category.type_id,
            "name":
                sub.name,
            "keywords":
                keywords
        })

    return prepared

def check_learning_rule(
    merchant,
    learning_rules
):
    merchant = merchant.lower()
    for rule in learning_rules:
        if (
            rule.merchant_name.lower()
            == merchant
        ):
            return {
                "category_id":
                    rule.category_id,
                "subcategory_id":
                    rule.subcategory_id
            }
    return None

from rapidfuzz import fuzz

import re

def match_keywords(
    description,
    prepared_subcategories,
    allowed_type_id=None
):
    text = normalize_description(description)
    best_score = 0
    best_match = None
    words = text.split()

    for sub in prepared_subcategories:
        score = 0
        for keyword in sub["keywords"]:
            keyword = keyword.lower().strip()
            # Exact word match
            pattern = (
                r'\b'
                + re.escape(keyword)
                + r'\b'
            )

            if re.search(pattern, text):
                score += 100
                continue

            # Fuzzy only for long keywords
            if len(keyword) >= 7:
                for word in words:
                    fuzzy_score = fuzz.ratio(
                        keyword,
                        word
                    )
                    if fuzzy_score >= 90:
                        score += 50
                        break

        if score > best_score:
            best_score = score
            best_match = sub

    if best_match and best_score >= 100:
        return {
            "type_id":
                best_match["type_id"],
            "category_id":
                best_match["category_id"],
            "subcategory_id":
                best_match["id"],
            "score":
                best_score
        }

    return None

def categorize_transaction(
    description,
    amount,
    prepared_subcategories,
    learning_rules
):

    merchant = extract_merchant(
        description
    )
    learned = check_learning_rule(
        merchant,
        learning_rules
    )
    type_id = 1 if amount > 0 else 2;
    filtered_subcategories = [
        x
        for x in prepared_subcategories
        if x["type_id"] == type_id
    ]
    if learned:
        return {
            "type_id":
                type_id,
            "category_id":
                learned[
                    "category_id"
                ],
            "subcategory_id":
                learned[
                    "subcategory_id"
                ]
        }

    keyword_match = match_keywords(
        description,
        filtered_subcategories
    )

    if keyword_match:
        return {
            "type_id":
                type_id,
            "category_id":
                keyword_match[
                    "category_id"
                ],
            "subcategory_id":
                keyword_match[
                    "subcategory_id"
                ]
        }

    return {
        "type_id":
            type_id,
        "category_id": None,
        "subcategory_id": None
    }