*** Settings ***
Documentation     Prajna step 9: update the approved quotation / purchase order in the ERP.
...               Started by the approval workflow. It stops at once when there is no recorded approval.
Library           confirm_pos.py

*** Variables ***
${OUT_DIR}        ${CURDIR}/output

*** Test Cases ***
Update Approved Purchase Order In ERP
    ${job}=    Load Approved Selection    ${OUT_DIR}
    Log To Console    \nWorkflow ${job}[workflow] approved by ${job}[by]
    # The approved RFQs come first: the others are only cancelled after the purchase order is confirmed
    FOR    ${rfq}    IN    @{job}[rfqs]
        ${r}=    Update Rfq After Approval    ${rfq}    ${job}
        Log To Console    ${r}[rfq] | ${r}[vendor] | ${r}[action]
        Save Update Result    ${OUT_DIR}    ${job}    ${r}
    END
    Check All Approved Orders Confirmed    ${OUT_DIR}    ${job}
