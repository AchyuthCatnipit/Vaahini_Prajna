*** Settings ***
Documentation     Prajna step 7: attach the comparison report and the original quotations
...               to every RFQ of the current comparison in Odoo.
Library           attach_documents.py

*** Variables ***
${OUT_DIR}        ${CURDIR}/output
${QUOTES_DIR}     ${CURDIR}/input/quotes

*** Test Cases ***
Attach Report And Quotations To RFQs
    ${report}=    Create Comparison Report    ${OUT_DIR}
    Log To Console    \nReport: ${report}
    ${rfqs}=    Rfqs In Comparison    ${OUT_DIR}
    Should Not Be Empty    ${rfqs}    No RFQs in the comparison
    FOR    ${rfq}    IN    @{rfqs}
        ${r}=    Attach Documents    ${rfq}    ${report}    ${QUOTES_DIR}
        Log To Console    ${rfq} | added: ${r}[added] | already there: ${r}[already] | skipped: ${r}[skipped]
    END
