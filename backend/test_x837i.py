import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from x837i import ClaimDataError, generate_837I


def sample():
    return pd.read_csv("sample_claims_837i.csv", dtype=str, keep_default_na=False)


def test_institutional_claim_segments():
    edi = generate_837I(sample())
    assert "ST*837*0001*005010X223A2~" in edi
    assert "CLM*" in edi and ":A:1*" in edi
    assert "SV2*0240*HC:T1019*120.00*UN*4~" in edi
    assert "DTP*434*RD8*20260105-20260105~" in edi
    assert "HI*ABK:G809~" in edi
    assert "SV1" not in edi
    assert "*ZZ*EMEDNYBAT      *" in edi
    assert "GS*HC*ABC123*EMEDNYBAT*" in edi
    assert "NM1*41*2*Sample Agency*****46*ABC123~" in edi
    assert "NM1*40*2*NYSDOH*****46*141797357~" in edi
    assert "NM1*PR*2*NYSDOH*****PI*141797357~" in edi
    assert "HI*BE:24:::2946*BE:85:::36001~" in edi
    assert "REF*G2" not in edi
    assert "*0*T*:~" in edi


def test_usage_indicator_production_and_provider_reference():
    df = sample()
    df.loc[0, "usage_indicator"] = "P"
    df.loc[0, "provider_mmis_id"] = "01234567"
    df.loc[0, "locator_code"] = "003"
    edi = generate_837I(df)
    assert "*0*P*:~" in edi
    assert "REF*G2*01234567003~" in edi


def test_fips_is_optional():
    df = sample()
    df.loc[0, "county_fips"] = ""
    assert "HI*BE:24:::2946~" in generate_837I(df)


def test_missing_data_is_refused_not_defaulted():
    df = sample()
    df.loc[0, "member_id"] = ""
    with pytest.raises(ClaimDataError, match="member_id"):
        generate_837I(df)


@pytest.mark.parametrize(
    "column,value,message",
    [
        ("patient_gender", "U", "M or F"),
        ("revenue_code", "240", "4 digits"),
        ("type_of_bill", "81", "3 digits"),
        ("diagnosis_code", "G8", "ICD-10"),
        ("type_of_bill", "817", "original_claim_number"),
        ("billing_provider_zip", "12207", "9-digit"),
        ("quantity", "1~SE*1*0001", "quantity"),
        ("charged_amount", "nan", "amount"),
        ("charged_amount", "-5", "amount"),
        ("patient_status_code", "", "patient_status_code"),
        ("rate_code", "29", "4 digits"),
        ("rate_code", "", "rate_code"),
        ("county_fips", "360", "5 digits"),
        ("etin", "AB*C", "etin"),
        ("usage_indicator", "X", "T or P"),
    ],
)
def test_rejects_bad_values(column, value, message):
    df = sample()
    df.loc[0, column] = value
    with pytest.raises(ClaimDataError, match=message):
        generate_837I(df)


def test_replacement_claim_carries_original_claim_number():
    df = sample()
    df.loc[0, "type_of_bill"] = "817"
    df.loc[0, "original_claim_number"] = "ABC123"
    assert "REF*F8*ABC123~" in generate_837I(df)


def test_file_passes_pyx12_structure_check(tmp_path):
    validator = Path(sys.executable).parent / "x12valid"
    if not validator.exists() and not shutil.which("x12valid"):
        pytest.skip("pyx12 is not installed")
    path = tmp_path / "claim.edi"
    path.write_text(generate_837I(sample()))
    result = subprocess.run([str(validator), str(path)], capture_output=True, text=True)
    assert "OK" in result.stdout + result.stderr, result.stdout + result.stderr


def test_control_characters_cannot_split_a_segment():
    df = sample()
    df.loc[0, "patient_last_name"] = "Doe\nHL*9*1*22*0~"
    edi = generate_837I(df)
    assert "\nHL*9*" not in edi
