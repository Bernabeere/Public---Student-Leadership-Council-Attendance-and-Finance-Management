/*
 * SLC UI helpers
 * - Locks the submit button of a form after it is submitted, so a
 *   double-click cannot record a payment or a student twice.
 */
(function () {
    "use strict";

    function unlock(form) {
        form.querySelectorAll("button.is-loading, input.is-loading").forEach(function (el) {
            el.classList.remove("is-loading");
            el.disabled = false;
        });
    }

    document.addEventListener("submit", function (event) {
        const form = event.target;

        if (!(form instanceof HTMLFormElement)) {
            return;
        }

        // Pages can opt out with data-no-lock; GET forms are harmless.
        if (form.hasAttribute("data-no-lock") || form.method.toLowerCase() !== "post") {
            return;
        }

        // Another script (for example a confirmation) cancelled the submit.
        if (event.defaultPrevented) {
            return;
        }

        const button = event.submitter || form.querySelector("button[type='submit']");

        if (
            !button ||
            button.classList.contains("global-welcome-logout") ||
            button.closest(".slc-account-menu")
        ) {
            return;
        }

        // Disable on the next tick so the button's own value is still sent.
        window.setTimeout(function () {
            button.classList.add("is-loading");
            button.disabled = true;
        }, 0);

        // Safety net: never leave a button locked if the server is slow.
        window.setTimeout(function () {
            unlock(form);
        }, 15000);
    });

    // ------------------------------------------------------------
    // Three-bar account menu in the header (Change Password, Log Out)
    // ------------------------------------------------------------
    (function () {
        var toggle = document.getElementById("slcMenuToggle");
        var menu = document.getElementById("slcAccountMenu");

        if (!toggle || !menu) {
            return;
        }

        function place() {
            // Fixed position, so the header's clipping never cuts it off.
            var box = toggle.getBoundingClientRect();

            menu.style.top = (box.bottom + 8) + "px";
            menu.style.right = Math.max(8, window.innerWidth - box.right) + "px";
        }

        function setOpen(open, returnFocus) {
            menu.hidden = !open;
            toggle.setAttribute("aria-expanded", open ? "true" : "false");

            if (open) {
                place();
            } else if (returnFocus) {
                toggle.focus();
            }
        }

        toggle.addEventListener("click", function (event) {
            event.stopPropagation();
            setOpen(menu.hidden, false);
        });

        document.addEventListener("click", function (event) {
            if (!menu.hidden && !menu.contains(event.target)) {
                setOpen(false, false);
            }
        });

        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && !menu.hidden) {
                setOpen(false, true);
            }
        });

        window.addEventListener("resize", function () {
            setOpen(false, false);
        });

        window.addEventListener("scroll", function () {
            if (!menu.hidden) {
                place();
            }
        }, { passive: true });
    })();

    // Coming back with the browser's Back button restores the page as it
    // was, with the button still locked, so release every lock.
    window.addEventListener("pageshow", function () {
        document.querySelectorAll("form").forEach(unlock);
    });
})();
