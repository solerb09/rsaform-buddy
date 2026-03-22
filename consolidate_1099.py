#!/usr/bin/env python3
"""
Consolidate 1099-DIV and 1099-B summary totals from Fidelity Consolidated
Form 1099 PDFs in the current directory into a single CSV.
"""

import csv
import glob
import os
import re
import sys

try:
    import fitz  # PyMuPDF
except ImportError:
    print("PyMuPDF is required. Install it with: pip install pymupdf")
    sys.exit(1)


def extract_text(pdf_path):
    """Extract text from a PDF using PyMuPDF."""
    try:
        doc = fitz.open(pdf_path)
        text = ""
        for page in doc:
            text += page.get_text()
        doc.close()
        return text
    except Exception as e:
        print(f"Warning: Failed to extract text from {pdf_path}: {e}")
        return ""


def parse_1099_div(text):
    """Parse 1099-DIV values from extracted text."""
    ordinary = 0.0
    qualified = 0.0

    m = re.search(r"1a Total Ordinary Dividends\s*\.+\s*([\d,.]+)", text)
    if m:
        ordinary = float(m.group(1).replace(",", ""))

    m = re.search(r"1b Qualified Dividends\s*\.+\s*([\d,.]+)", text)
    if m:
        qualified = float(m.group(1).replace(",", ""))

    return ordinary, qualified


def parse_1099_b_summary(text):
    """Parse 1099-B summary table values from extracted text."""
    # In the extracted text, the summary table layout is:
    #   [column headers]
    #   <6 numbers>          ← these belong to the NEXT label
    #   "Short-term ... not reported"
    #   <6 numbers>          ← these belong to the NEXT label
    #   ...
    # So the first set of 6 numbers after headers = ST Reported,
    # and the numbers BEFORE "Short-term ... not reported" label = ST Reported,
    # while the numbers AFTER that label = ST Not Reported.

    st_reported = {"proceeds": 0.0, "cost_basis": 0.0, "gain_loss": 0.0}
    st_not_reported = {"proceeds": 0.0, "cost_basis": 0.0, "gain_loss": 0.0}

    lines = text.split("\n")

    # Find the summary section and skip past the column headers
    i = 0
    while i < len(lines):
        if "Summary of" in lines[i] and "Proceeds From Broker" in lines[i]:
            break
        i += 1

    if i >= len(lines):
        return st_reported, st_not_reported

    # Skip past column header lines until we hit the first number
    i += 1
    while i < len(lines):
        line = lines[i].strip()
        if line and re.match(r'^-?[\d,.]+$', line):
            break
        i += 1

    # First block of 6 numbers = Short-term reported to IRS
    nums = collect_numbers(lines, i)
    if len(nums) >= 5:
        st_reported["proceeds"] = nums[0]
        st_reported["cost_basis"] = nums[1]
        st_reported["gain_loss"] = nums[4]

    # Now find "Short-term transactions for which basis is not reported"
    while i < len(lines):
        if "Short-term transactions for which basis is not reported" in lines[i]:
            nums = collect_numbers(lines, i + 1)
            if len(nums) >= 5:
                st_not_reported["proceeds"] = nums[0]
                st_not_reported["cost_basis"] = nums[1]
                st_not_reported["gain_loss"] = nums[4]
            break
        if "1099-B amounts are reported individually" in lines[i]:
            break
        i += 1

    return st_reported, st_not_reported


def collect_numbers(lines, start_index):
    """Collect numeric values from consecutive lines starting at start_index."""
    nums = []
    i = start_index
    while i < len(lines) and len(nums) < 6:
        line = lines[i].strip()
        if line == "":
            i += 1
            continue
        # Try to parse as a number
        try:
            nums.append(float(line.replace(",", "")))
            i += 1
        except ValueError:
            # Check for UNKNOWN (used in some rows)
            if line == "UNKNOWN":
                nums.append(0.0)
                i += 1
            else:
                break
    return nums


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    input_dir = os.path.join(script_dir, "forms")
    output_dir = os.path.join(script_dir, "output")

    if not os.path.isdir(input_dir):
        print(f"Input folder not found: {input_dir}")
        print("Create a 'forms/' folder and place your 1099 PDFs inside.")
        sys.exit(1)

    os.makedirs(output_dir, exist_ok=True)

    pdf_files = sorted(glob.glob(os.path.join(input_dir, "*.pdf")))

    if not pdf_files:
        print(f"No PDF files found in {input_dir}")
        sys.exit(1)

    print(f"Found {len(pdf_files)} PDF file(s):")
    for f in pdf_files:
        print(f"  - {f}")

    # Accumulators
    total_ordinary = 0.0
    total_qualified = 0.0
    total_st_reported = {"proceeds": 0.0, "cost_basis": 0.0, "gain_loss": 0.0}
    total_st_not_reported = {"proceeds": 0.0, "cost_basis": 0.0, "gain_loss": 0.0}

    for pdf in pdf_files:
        print(f"\nProcessing: {pdf}")
        text = extract_text(pdf)
        if not text:
            continue

        ordinary, qualified = parse_1099_div(text)
        st_reported, st_not_reported = parse_1099_b_summary(text)

        print(f"  1099-DIV: Ordinary={ordinary}, Qualified={qualified}")
        print(f"  1099-B ST Reported:     Proceeds={st_reported['proceeds']}, "
              f"Cost Basis={st_reported['cost_basis']}, Gain/Loss={st_reported['gain_loss']}")
        print(f"  1099-B ST Not Reported: Proceeds={st_not_reported['proceeds']}, "
              f"Cost Basis={st_not_reported['cost_basis']}, Gain/Loss={st_not_reported['gain_loss']}")

        total_ordinary += ordinary
        total_qualified += qualified
        total_st_reported["proceeds"] += st_reported["proceeds"]
        total_st_reported["cost_basis"] += st_reported["cost_basis"]
        total_st_reported["gain_loss"] += st_reported["gain_loss"]
        total_st_not_reported["proceeds"] += st_not_reported["proceeds"]
        total_st_not_reported["cost_basis"] += st_not_reported["cost_basis"]
        total_st_not_reported["gain_loss"] += st_not_reported["gain_loss"]

    # Write CSV
    output_file = os.path.join(output_dir, "consolidated_1099.csv")
    rows = [
        ("Field", "Value"),
        ("Total Ordinary Dividends", f"{total_ordinary:.2f}"),
        ("Total Qualified Dividends", f"{total_qualified:.2f}"),
        ("ST Reported - Total Proceeds", f"{total_st_reported['proceeds']:.2f}"),
        ("ST Reported - Total Cost Basis", f"{total_st_reported['cost_basis']:.2f}"),
        ("ST Reported - Realized Gain/Loss", f"{total_st_reported['gain_loss']:.2f}"),
        ("ST Not Reported - Total Proceeds", f"{total_st_not_reported['proceeds']:.2f}"),
        ("ST Not Reported - Total Cost Basis", f"{total_st_not_reported['cost_basis']:.2f}"),
        ("ST Not Reported - Realized Gain/Loss", f"{total_st_not_reported['gain_loss']:.2f}"),
    ]

    with open(output_file, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerows(rows)

    print(f"\nConsolidated results written to: {output_file}")
    print("\nSummary:")
    for field, value in rows[1:]:
        print(f"  {field}: ${value}")


if __name__ == "__main__":
    main()
