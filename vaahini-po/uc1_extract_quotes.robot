*** Settings ***
Documentation     Use Case 1 - Step 6 (AI): extract supplier quotations with Bedrock,
...               update RFQ prices and delivery dates in Odoo.
...               Only replies for OPEN RFQs that were not read before are sent to the AI.
Library           ai_quotes.py
Library           validate_quotes.py
Library           OperatingSystem
Library           Collections

*** Variables ***
${QUOTES_DIR}     ${CURDIR}/input/quotes
${OUT}            ${CURDIR}/output/quotes_extracted.json

*** Test Cases ***
Extract Quotations With AI
    @{files}=    List Files In Directory    ${QUOTES_DIR}    *.txt    absolute=True
    ${all}=    Create List
    ${failed}=    Create List
    FOR    ${f}    IN    @{files}
        ${why}=    Quote Needs Extraction    ${f}
        IF    '${why}' != 'extract'
            Log To Console    \n${f}: ${why}
            CONTINUE
        END
        # One quotation that fails (e.g. no connection to AWS) never stops the others; it is tried again next run
        TRY
            ${q}=    Read One Quotation    ${f}
            Append To List    ${all}    ${q}
        EXCEPT    AS    ${error}
            Log To Console    ${SPACE}${SPACE}FAILED: ${error}
            Append To List    ${failed}    ${f}: ${error}
        END
    END
    ${count}=    Get Length    ${all}
    Log To Console    \nNew quotations read by AI: ${count}
    IF    ${count} > 0
        # Demo accuracy check against the sample emails - a warning only, real vendors quote other prices
        ${problems}=    Check Sample Answers    ${all}
        Log To Console    AI accuracy check (demo samples): ${problems}
    END
    Should Be Empty    ${failed}    Quotations not read, will be tried again: ${failed}

*** Keywords ***
Read One Quotation
    [Arguments]    ${f}
    ${q}=    Extract Quote    ${f}
    Log To Console    \n${q}[rfq] | ${q}[vendor] | tokens used: ${q}[tokens]
    Log To Console    ${SPACE}${SPACE}GST included: ${q}[gst_included] | GSTIN: ${q}[supplier_gstin] | payment: ${q}[payment_terms] | freight: ${q}[freight] | valid: ${q}[validity_days] days
    ${lines}=    Set Variable    ${q}[lines]
    FOR    ${l}    IN    @{lines}
        Log To Console    ${SPACE}${SPACE}-> ${l}[product] | Rs ${l}[unit_price] - ${l}[discount_percent]% = Rs ${l}[effective_unit_price] | ${l}[delivery_days] days | in stock: ${l}[available]
        Log To Console    ${SPACE}${SPACE}${SPACE}${SPACE}${SPACE}qty ${l}[quoted_qty] | GST ${l}[gst_percent]% | warranty: ${l}[warranty] | offered: ${l}[specification]
    END
    ${q}=    Validate Quote    ${q}
    ${checks}=    Checks Text    ${q}
    Log To Console    ${SPACE}${SPACE}Checked against RFQ and supplier master: ${checks}
    # Saved one by one, BEFORE the RFQ is marked as read, so a later failure never loses a quotation
    ${one}=    Create List    ${q}
    Save Extracted Quotes    ${one}    ${OUT}
    ${n}=    Update Rfq From Quote    ${q}
    Log To Console    ${SPACE}${SPACE}Odoo: ${n} lines updated
    RETURN    ${q}
