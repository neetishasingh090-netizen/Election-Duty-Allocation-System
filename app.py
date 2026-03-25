from flask import Flask, render_template, request, send_from_directory
import pandas as pd
from datetime import datetime
import random

app = Flask(__name__)

# =========================================================
# BLOCK TEXT → BLOCK NUMBER NORMALIZATION
# =========================================================
def normalize_block(text):
    if pd.isna(text):
        return 0

    text = str(text)

    if any(x in text for x in ["ब्लॉक बिल्हा", "नगरीय निकाय बिल्हा"]):
        return 29
    if any(x in text for x in ["नगरीय निकाय कोटा", "ब्लॉक कोटा"]):
        return 25
    if "ब्लॉक मस्तूरी" in text:
        return 32
    if any(x in text for x in ["ब्लॉक तखतपुर", "नगरीय निकाय तखतपुर"]):
        return 28
    if any(x in text for x in ["नगरीय निकाय बिलासपुर"]):
        return 30
    return 0

BLOCK_NAME_MAP = {
    25: "कोटा",
    28: "तखतपुर",
    29: "बिल्हा",
    32: "मस्तूरी",
    30: "बिलासपुर"
}

BLOCK_CODE_MAP = {
    "कोटा": 25,
    "तखतपुर": 28,
    "बिल्हा": 29,
    "मस्तूरी": 32,
    "बिलासपुर":30
}

# =========================================================
# AGE CALCULATION
# =========================================================
def calculate_age(dob):
    try:
        dob = pd.to_datetime(dob, dayfirst=True)
        today = pd.Timestamp(datetime.today().date())
        return (today - dob).days // 365
    except:
        return None


# =========================================================
# ROUTES
# =========================================================
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/process", methods=["POST"])
def process():

    # ---------------- USER INPUT ----------------
    allocation_mode = request.form.get("allocation_mode")  # single / all

    if allocation_mode == "all":
        blocks_to_allocate = [25, 28, 29, 32, 30]
    else:
        blocks_to_allocate = [int(request.form["block"])]

    include_62_plus = request.form.get("include_62_plus") == "yes"
    include_divyang = request.form.get("include_divyang") == "yes"

    # 🔥 NEW: BLOCK RULE STRICTNESS (VS ALWAYS HARD)
    res_block_rule = request.form.get("res_block_rule", "hard")
    work_block_rule = request.form.get("work_block_rule", "hard")
    voter_block_rule = request.form.get("voter_block_rule", "soft")

    # ---------------- FILE LOAD ----------------
    emp_file = request.files["employee_file"]
    req_file = request.files["requirement_file"]

    df = pd.read_excel(emp_file)
    req_df = pd.read_excel(req_file)
    req_df["_block_code"] = req_df["Block"].astype(str).map(BLOCK_CODE_MAP)

    # ---------------- BLOCK NORMALIZATION ----------------
    df["_res_block_no"] = df["निवास का ब्लाक"].apply(normalize_block)
    df["_work_block_no"] = df["कार्यस्थल का ब्लाक"].apply(normalize_block)
    df["_voter_block_no"] = df["मतदाता सूची में जहां नाम है वह ब्लाक"].apply(normalize_block)

    # ---------------- AGE FILTER ----------------
    df["_age"] = df["जन्म दिनांक"].apply(calculate_age)
    if not include_62_plus:
        df = df[df["_age"] < 62]

    # ---------------- DIVYANG FILTER ----------------
    if not include_divyang:
        df = df[~df["क्या दिव्यांग है ?"].astype(str).str.contains("Yes", na=False)]

    # ---------------- ALLOCATION POOL ----------------
    pool = df.copy()
    all_allocated = []

    # ---------------- ROLE + CLASS HIERARCHY ----------------
    role_rules = {
        "P0": ["प्रथम वर्ग", "द्वितीय वर्ग", "तृतीय वर्ग"],
        "P1": ["द्वितीय वर्ग", "तृतीय वर्ग"],
        "P2": ["तृतीय वर्ग"],
        "P3": ["द्वितीय वर्ग", "तृतीय वर्ग"],
    }

    # =========================================================
    # BLOCK LOOP
    # =========================================================
    for selected_block in blocks_to_allocate:

        # -------- HARD ELIGIBILITY FILTER --------
        conditions = [
            pool["निवास विधानसभा"] != selected_block,
            pool["कार्य विधानसभा"] != selected_block,
            pool["मतदाता विधानसभा"] != selected_block,
        ]

        if res_block_rule == "hard":
            conditions.append(pool["_res_block_no"] != selected_block)

        if work_block_rule == "hard":
            conditions.append(pool["_work_block_no"] != selected_block)

        if voter_block_rule == "hard":
            conditions.append(pool["_voter_block_no"] != selected_block)

        eligible_df = pool[pd.concat(conditions, axis=1).all(axis=1)]

        # -------- REQUIREMENT --------
        req_row = req_df[req_df["_block_code"] == selected_block]
        if req_row.empty:
            continue

        req = req_row.iloc[0]
        allocated = []

        for role in ["P0", "P1", "P2", "P3"]:
            required = int(req[role])

            for _ in range(required):

                # ---- GENDER FILTER ----
                if role == "P3":
                    gender_pool = eligible_df[
                        eligible_df["लिंग"].astype(str).str.contains("महिला", na=False)
                    ]
                else:
                    gender_pool = eligible_df[
                        eligible_df["लिंग"].astype(str).str.contains("पुरुष", na=False)
                    ]

                role_pool = pd.DataFrame()

                for cls in role_rules[role]:
                    temp = gender_pool[gender_pool["वर्ग"].astype(str) == cls]
                    if not temp.empty:
                        role_pool = temp
                        break

                if role_pool.empty:
                    break

                # ---- SOFT BLOCK RELAXATION (NEVER VS) ----
                soft_pool = role_pool.copy()

                if res_block_rule == "soft":
                    temp = soft_pool[soft_pool["_res_block_no"] != selected_block]
                    if not temp.empty:
                        soft_pool = temp

                if work_block_rule == "soft":
                    temp = soft_pool[soft_pool["_work_block_no"] != selected_block]
                    if not temp.empty:
                        soft_pool = temp

                if voter_block_rule == "soft":
                    temp = soft_pool[soft_pool["_voter_block_no"] != selected_block]
                    if not temp.empty:
                        soft_pool = temp

                chosen = soft_pool.sample(1).iloc[0]

                record = chosen.to_dict()
                record["ड्यूटी ब्लॉक"] = BLOCK_NAME_MAP.get(selected_block, selected_block)
                record["मतदान दल में पद"] = role
                allocated.append(record)

                pool = pool[pool["कर्मचारी कोड"] != chosen["कर्मचारी कोड"]]
                eligible_df = eligible_df[eligible_df["कर्मचारी कोड"] != chosen["कर्मचारी कोड"]]

        all_allocated.extend(allocated)

    # ---------------- OUTPUT ----------------
    allocated_df = pd.DataFrame(all_allocated)
    remaining_df = pool.copy()

    internal_cols = [
        "_res_block_no",
        "_work_block_no",
        "_voter_block_no",
        "_age"
    ]

    allocated_df.drop(columns=[c for c in internal_cols if c in allocated_df.columns], inplace=True)
    remaining_df.drop(columns=[c for c in internal_cols if c in remaining_df.columns], inplace=True)

    allocated_df.to_excel("allocated.xlsx", index=False)
    remaining_df.to_excel("remaining.xlsx", index=False)

    return render_template(
        "result.html",
        allocated_file="allocated.xlsx",
        remaining_file="remaining.xlsx"
    )


@app.route("/booth_allocation", methods=["POST"])
def booth_allocation():

    file = request.files["allocated_file"]
    df = pd.read_excel(file)

    df["_row_index"] = range(len(df))

    p0 = df[df["मतदान दल में पद"] == "P0"]
    p1 = df[df["मतदान दल में पद"] == "P1"]
    p2 = df[df["मतदान दल में पद"] == "P2"]
    p3 = df[df["मतदान दल में पद"] == "P3"]

    booth_count = min(len(p0), len(p1), len(p2), len(p3))

    booth_numbers = list(range(1, booth_count + 1))
    random.shuffle(booth_numbers)

    booth_map = {}

    for i in range(booth_count):
        booth_no = booth_numbers[i]
        booth_map[p0.iloc[i]["_row_index"]] = booth_no
        booth_map[p1.iloc[i]["_row_index"]] = booth_no
        booth_map[p2.iloc[i]["_row_index"]] = booth_no
        booth_map[p3.iloc[i]["_row_index"]] = booth_no

    df["दल क्रमांक"] = df["_row_index"].map(booth_map)
    df.drop(columns=["_row_index"], inplace=True)

    df.to_excel("booth_allocation.xlsx", index=False)

    return render_template(
        "booth_result.html",
        booth_file="booth_allocation.xlsx"
    )


@app.route("/download/<filename>")
def download(filename):
    return send_from_directory(".", filename, as_attachment=True)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
