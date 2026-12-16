def normalize_columns(df):
    columns = {col.lower().strip(): col for col in df.columns}

    def find_column(possible_names):
        for key in columns:
            for name in possible_names:
                if name in key:
                    return columns[key]
        return None

    date_col = find_column(["date"])
    desc_col = find_column(["description", "details", "narration"])
    debit_col = find_column(["debit", "withdrawal"])
    credit_col = find_column(["credit", "deposit"])

    return date_col, desc_col, debit_col, credit_col