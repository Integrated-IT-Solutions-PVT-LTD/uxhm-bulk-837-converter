import re
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation

import pandas as pd

VERSION = "005010X223A2"

REQUIRED_COLUMNS = [
    "billing_provider_name",
    "billing_provider_npi",
    "billing_provider_tax_id",
    "billing_provider_address",
    "billing_provider_city",
    "billing_provider_state",
    "billing_provider_zip",
    "submitter_name",
    "submitter_contact",
    "submitter_phone",
    "receiver_name",
    "receiver_id",
    "member_id",
    "patient_first_name",
    "patient_last_name",
    "patient_dob",
    "patient_gender",
    "patient_address",
    "patient_city",
    "patient_state",
    "patient_zip",
    "type_of_bill",
    "patient_status_code",
    "service_date",
    "revenue_code",
    "quantity",
    "charged_amount",
    "diagnosis_code",
]

ZIP_PLUS_FOUR_PATTERN = re.compile(r"^[0-9]{9}$")
DIAGNOSIS_PATTERN = re.compile(r"^[A-TV-Z][0-9][0-9A-Z]{1,5}$")
QUANTITY_PATTERN = re.compile(r"^[0-9]{1,8}(\.[0-9]{1,3})?$")
TYPE_OF_BILL_PATTERN = re.compile(r"^[0-9]{3}$")
REVENUE_CODE_PATTERN = re.compile(r"^[0-9]{4}$")
DATE_FORMATS = ("%Y%m%d", "%Y-%m-%d", "%m/%d/%Y")
REPLACEMENT_FREQUENCIES = ("7", "8")


class ClaimDataError(ValueError):
    pass


def _text(row, column):
    value = row.get(column)
    if value is None or pd.isna(value):
        return ""
    return str(value).strip()


def _date(value, column):
    for date_format in DATE_FORMATS:
        try:
            return datetime.strptime(value, date_format).strftime("%Y%m%d")
        except ValueError:
            continue
    raise ClaimDataError(f"{column} '{value}' is not a valid date")


def _money(value, column):
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ClaimDataError(f"{column} '{value}' is not a valid amount")
    if not amount.is_finite() or amount < 0 or amount >= Decimal("1000000000"):
        raise ClaimDataError(f"{column} '{value}' is not a valid amount")
    return f"{amount:.2f}"


def _clean(value):
    return re.sub(r"[*~:^\x00-\x1f\x7f]+", " ", value).strip()


def _diagnoses(row):
    principal = _text(row, "diagnosis_code").replace(".", "").upper()
    others = [code.replace(".", "").upper() for code in _text(row, "other_diagnosis_codes").split("|") if code.strip()]
    for code in [principal, *others]:
        if not DIAGNOSIS_PATTERN.match(code):
            raise ClaimDataError(f"diagnosis code '{code}' is not a valid ICD-10 code")
    return principal, others


def validate_row(row):
    missing = [column for column in REQUIRED_COLUMNS if not _text(row, column)]
    if missing:
        raise ClaimDataError("missing " + ", ".join(missing))

    if _text(row, "patient_gender").upper() not in ("M", "F"):
        raise ClaimDataError("patient_gender must be M or F")
    if not ZIP_PLUS_FOUR_PATTERN.match(re.sub(r"[^0-9]", "", _text(row, "billing_provider_zip"))):
        raise ClaimDataError("billing_provider_zip must be a 9-digit ZIP")
    if not TYPE_OF_BILL_PATTERN.match(_text(row, "type_of_bill")):
        raise ClaimDataError("type_of_bill must be 3 digits")
    if not QUANTITY_PATTERN.match(_text(row, "quantity")):
        raise ClaimDataError("quantity must be a number")
    if not REVENUE_CODE_PATTERN.match(_text(row, "revenue_code")):
        raise ClaimDataError("revenue_code must be 4 digits")
    if _text(row, "type_of_bill")[2] in REPLACEMENT_FREQUENCIES and not _text(row, "original_claim_number"):
        raise ClaimDataError("original_claim_number is required for a replacement or void claim")


def generate_837I(df: pd.DataFrame) -> str:
    if len(df) == 0:
        raise ClaimDataError("no claims to convert")

    problems = []
    for position, (_, row) in enumerate(df.iterrows(), start=1):
        try:
            validate_row(row)
        except ClaimDataError as error:
            problems.append(f"row {position}: {error}")
    if problems:
        raise ClaimDataError("; ".join(problems))

    first = df.iloc[0]
    now = datetime.now()
    short_date = now.strftime("%y%m%d")
    full_date = now.strftime("%Y%m%d")
    time_str = now.strftime("%H%M")
    isa_control = str(uuid.uuid4().int)[:9].zfill(9)
    gs_control = str(uuid.uuid4().int)[:9].zfill(9)
    st_control = "0001"

    sender = _clean(_text(first, "billing_provider_tax_id"))
    receiver_id = _clean(_text(first, "receiver_id"))
    tax_id = _clean(_text(first, "billing_provider_tax_id"))
    npi = _clean(_text(first, "billing_provider_npi"))
    taxonomy = _clean(_text(first, "billing_provider_taxonomy"))

    seg = [
        f"ISA*00*{' ' * 10}*00*{' ' * 10}*ZZ*{sender.ljust(15)[:15]}*ZZ*{receiver_id.ljust(15)[:15]}"
        f"*{short_date}*{time_str}*^*00501*{isa_control}*0*P*:~",
        f"GS*HC*{sender}*{receiver_id}*{full_date}*{time_str}*{gs_control}*X*{VERSION}~",
        f"ST*837*{st_control}*{VERSION}~",
        f"BHT*0019*00*{uuid.uuid4().hex[:16]}*{full_date}*{time_str}*CH~",
        f"NM1*41*2*{_clean(_text(first, 'submitter_name'))}*****46*{tax_id}~",
        f"PER*IC*{_clean(_text(first, 'submitter_contact'))}*TE*{re.sub(r'[^0-9]', '', _text(first, 'submitter_phone'))}~",
        f"NM1*40*2*{_clean(_text(first, 'receiver_name'))}*****46*{receiver_id}~",
        "HL*1**20*1~",
    ]
    if taxonomy:
        seg.append(f"PRV*BI*PXC*{taxonomy}~")
    seg += [
        f"NM1*85*2*{_clean(_text(first, 'billing_provider_name'))}*****XX*{npi}~",
        f"N3*{_clean(_text(first, 'billing_provider_address'))}~",
        f"N4*{_clean(_text(first, 'billing_provider_city'))}*{_clean(_text(first, 'billing_provider_state'))}"
        f"*{re.sub(r'[^0-9]', '', _text(first, 'billing_provider_zip'))}~",
        f"REF*EI*{tax_id}~",
    ]

    hl = 1
    for position, (_, row) in enumerate(df.iterrows(), start=1):
        hl += 1
        bill_type = _text(row, "type_of_bill")
        frequency = bill_type[2]
        charge = _money(_text(row, "charged_amount"), "charged_amount")
        from_date = _date(_text(row, "service_date"), "service_date")
        through_date = _date(_text(row, "service_date_through") or _text(row, "service_date"), "service_date_through")
        claim_id = _clean(_text(row, "patient_control_number")) or f"{isa_control[:6]}{position:04d}"
        principal, others = _diagnoses(row)
        procedure = _clean(_text(row, "procedure_code"))
        modifier = _clean(_text(row, "modifier"))
        procedure_field = f"HC:{procedure}" + (f":{modifier}" if modifier else "") if procedure else ""

        seg += [
            f"HL*{hl}*1*22*0~",
            "SBR*P*18*******MC~",
            f"NM1*IL*1*{_clean(_text(row, 'patient_last_name'))}*{_clean(_text(row, 'patient_first_name'))}****MI*{_clean(_text(row, 'member_id'))}~",
            f"N3*{_clean(_text(row, 'patient_address'))}~",
            f"N4*{_clean(_text(row, 'patient_city'))}*{_clean(_text(row, 'patient_state'))}*{re.sub(r'[^0-9]', '', _text(row, 'patient_zip'))}~",
            f"DMG*D8*{_date(_text(row, 'patient_dob'), 'patient_dob')}*{_clean(_text(row, 'patient_gender')).upper()}~",
            f"NM1*PR*2*{_clean(_text(row, 'receiver_name'))}*****PI*{_clean(_text(row, 'receiver_id'))}~",
            f"CLM*{claim_id}*{charge}***{bill_type[:2]}:A:{frequency}**A*Y*Y~",
            f"DTP*434*RD8*{from_date}-{through_date}~",
            f"CL1*{_clean(_text(row, 'admission_type_code'))}*{_clean(_text(row, 'admission_source_code'))}*{_clean(_text(row, 'patient_status_code'))}~",
        ]
        if frequency in REPLACEMENT_FREQUENCIES:
            seg.append(f"REF*F8*{_clean(_text(row, 'original_claim_number'))}~")
        seg.append(f"HI*ABK:{principal}~")
        if others:
            seg.append("HI*" + "*".join(f"ABF:{code}" for code in others[:11]) + "~")

        attending_npi = _clean(_text(row, "attending_provider_npi"))
        if attending_npi:
            seg.append(
                f"NM1*71*1*{_clean(_text(row, 'attending_provider_last_name'))}"
                f"*{_clean(_text(row, 'attending_provider_first_name'))}****XX*{attending_npi}~"
            )

        seg += [
            f"LX*{position}~",
            f"SV2*{_clean(_text(row, 'revenue_code'))}*{procedure_field}*{charge}*UN*{_clean(_text(row, 'quantity'))}~",
            f"DTP*472*D8*{from_date}~",
        ]

    st_index = next(i for i, s in enumerate(seg) if s.startswith("ST*"))
    seg += [
        f"SE*{len(seg) - st_index + 1}*{st_control}~",
        f"GE*1*{gs_control}~",
        f"IEA*1*{isa_control}~",
    ]
    return "\n".join(seg)
