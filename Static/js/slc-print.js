
/*
 * SLC print helper.
 *
 * Normal page printing:
 * Prints only the page's .slc-print-area when available.
 * Falls back to printing the entire page when no print area exists.
 *
 * Receipt printing:
 * Detects when the receipt has finished loading inside
 * slcReceiptPrintFrame and opens the browser print dialog.
 */

(function () {
    "use strict";

    var area = null;
    var placeholder = null;
    var receiptPrintTimer = null;

    /*
     * RESTORE NORMAL PAGE CONTENT AFTER PRINTING
     */

    function restore() {
        if (!area || !placeholder || !placeholder.parentNode) {
            area = null;
            placeholder = null;
            return;
        }

        placeholder.parentNode.insertBefore(area, placeholder);
        placeholder.remove();

        area = null;
        placeholder = null;
    }

    /*
     * NORMAL SLC PAGE PRINTING
     */

    window.slcPrint = function () {

        // Prevent duplicate print operations.
        if (placeholder) {
            return;
        }

        area = document.querySelector(".slc-print-area");

        // If a print area exists, temporarily move it to the body.
        if (area && area.parentNode) {

            placeholder = document.createComment(
                "SLC print area position"
            );

            area.parentNode.insertBefore(placeholder, area);

            document.body.appendChild(area);
        }

        // If no print area exists, print the complete page.
        try {
            window.print();
        } catch (error) {
            console.error("SLC page printing failed:", error);
            restore();
            return;
        }

        // Restore the original page after the print dialog closes.
        window.setTimeout(restore, 1500);
    };

    /*
     * RESTORE AFTER BROWSER PRINTING
     */

    window.addEventListener("afterprint", function () {
        restore();
    });

    /*
     * HANDLE PRINT BUTTONS
     */

    document.addEventListener("click", function (event) {

        var target = event.target;

        if (!target || !target.closest) {
            return;
        }

        var button = target.closest("[data-slc-print]");

        if (button) {
            event.preventDefault();
            window.slcPrint();
        }

    });

    /*
     * RECEIPT PRINTING THROUGH THE HIDDEN IFRAME
     */

    function printReceiptFrame() {

        var receiptFrame = document.getElementById(
            "slcReceiptPrintFrame"
        );

        if (!receiptFrame || !receiptFrame.contentWindow) {
            console.error("SLC receipt print frame is unavailable.");
            return;
        }

        try {

            var receiptDocument = receiptFrame.contentDocument;

            if (
                !receiptDocument ||
                receiptDocument.readyState !== "complete" ||
                !receiptDocument.getElementById("receipt-page")
            ) {
                return;
            }

            receiptFrame.contentWindow.focus();
            receiptFrame.contentWindow.print();

        } catch (error) {

            console.error(
                "Unable to access or print the receipt frame:",
                error
            );

        }
    }

    /*
     * INITIALIZE RECEIPT PRINTING
     */

    function initializeReceiptPrinting() {

        var receiptFrame = document.getElementById(
            "slcReceiptPrintFrame"
        );

        if (!receiptFrame) {
            return;
        }

        receiptFrame.addEventListener("load", function () {

            window.clearTimeout(receiptPrintTimer);

            receiptPrintTimer = window.setTimeout(
                printReceiptFrame,
                300
            );

        });

    }

    if (document.readyState === "loading") {

        document.addEventListener(
            "DOMContentLoaded",
            initializeReceiptPrinting
        );

    } else {

        initializeReceiptPrinting();

    }

})();
