ERROR_RANGES = {
    "config": range(100, 200),
    "registry": range(200, 300),
    "group_buy": range(300, 400),
    "disputes": range(400, 500),
    "supplier_bond": range(500, 600),
    "reputation": range(600, 700),
    "smart_wallet": range(700, 800),
}


def validate_error_ranges(errors):
    """Reject duplicate or out-of-namespace contract error codes.

    Codes are unique across the whole workspace (not just per contract), because the
    off-chain error map keys on the number alone.
    """
    owner = {}
    names = set()
    for error in errors:
        contract = error["contract"]
        code = error["code"]
        if code in owner:
            where = "in " + contract if owner[code] == contract else f"in {owner[code]} and {contract}"
            raise ValueError(f"duplicate error code {code} {where}")
        owner[code] = contract
        if "name" in error:
            if (contract, error["name"]) in names:
                raise ValueError(f"duplicate error name {error['name']} in {contract}")
            names.add((contract, error["name"]))
        allowed = ERROR_RANGES.get(contract)
        if allowed is None or code not in allowed:
            raise ValueError(f"error code {code} is outside the {contract} namespace")
