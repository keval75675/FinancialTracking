import re
from rapidfuzz import fuzz


# 🔥 CLEAN TEXT
def clean_text(text):

    text = text.lower()

    text = re.sub(r'\d+', ' ', text)

    text = re.sub(r'[^a-zA-Z ]', ' ', text)

    text = re.sub(r'\s+', ' ', text)

    return text.strip()


# 🔥 CATEGORIZATION
def categorize(
    desc,
    amount,
    categories,
    subcategories
):

    desc = clean_text(desc)

    # 🔥 income / expense
    type_id = 1 if amount > 0 else 2

    best_score = 0
    best_category = None
    best_subcategory = None
    category_map = {
        c.id: c
        for c in categories
    }
    # 🔥 match
    for sub in subcategories:

        category = category_map.get(sub.category_id)

        if not category:
            continue

        compare_text = f"{category.name} {sub.name}"

        compare_text = clean_text(compare_text)

        score = fuzz.partial_ratio(desc, compare_text)
        
        if score > best_score:
            best_score = score
            best_category = category
            best_subcategory = sub

    # 🔥 threshold
    print(f"Description: {desc}, Best Match: {best_category.name if best_category else 'None'} - {best_subcategory.name if best_subcategory else 'None'}, Score: {best_score}")
    if best_score >= 52:

        return type_id, best_category.id, best_subcategory.id
        

    return type_id, None, None
    