import * as Chrome from "@point_of_sale/../tests/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/tours/utils/dialog_util";
import * as Notification from "@point_of_sale/../tests/tours/utils/generic_components/notification_util";
import * as Order from "@point_of_sale/../tests/tours/utils/generic_components/order_widget_util";
import * as PaymentScreen from "@point_of_sale/../tests/tours/utils/payment_screen_util";
import * as ReceiptScreen from "@point_of_sale/../tests/tours/utils/receipt_screen_util";
import * as ProductScreen from "@point_of_sale/../tests/tours/utils/product_screen_util";
import { scan_barcode } from "@point_of_sale/../tests/tours/utils/common";
import { registry } from "@web/core/registry";

const row = (name) => `.consign-card-popup tbody tr:contains("${name}")`;

/** A plain string in :value()/:contains() also matches "12" when "1" is expected. */
const exactly = (value) => `/^${value.replace(".", "[.]")}$/`;

function qtyIs(name, expected) {
    return {
        content: `quantity of ${name} is ${expected}`,
        trigger: `${row(name)} input`,
        run() {
            if (this.anchor.value !== expected) {
                throw new Error(`${name}: expected ${expected}, got ${this.anchor.value}`);
            }
        },
    };
}

function click(name, icon, expected) {
    return [
        { content: `${icon} on ${name}`, trigger: `${row(name)} button:has(.fa-${icon})`, run: "click" },
        // The re-render is asynchronous: wait for the value itself.
        { content: `${name} becomes ${expected}`, trigger: `${row(name)} input:value(${exactly(expected)})` },
    ];
}

function type(name, typed, expected) {
    return [
        {
            content: `type ${typed} for ${name}`,
            trigger: `${row(name)} input`,
            // hoot's "edit" loses the decimal point in number inputs ("2." is
            // not a valid number), so set the value and fire the event directly.
            run() {
                this.anchor.value = typed;
                this.anchor.dispatchEvent(new Event("change", { bubbles: true }));
            },
        },
        qtyIs(name, expected),
    ];
}

function available(name, expected) {
    return {
        content: `${expected} of ${name} available`,
        trigger: `${row(name)} .badge:contains(${exactly(expected)})`,
    };
}

function notListed(name) {
    return {
        content: `${name} is not offered`,
        trigger: `.consign-card-popup:not(:has(tbody tr:contains("${name}")))`,
    };
}

/** The order shows "2.00", or "1.13 kg" when the unit is not the default one. */
const lineQty = (value) => `/^\\s*${value.replace(".", "[.]")}(?![0-9.])/`;

function hasLine(productName, quantity) {
    return Order.hasLine({ productName, quantity: lineQty(quantity) });
}

const confirmRedemption = {
    content: "confirm the redemption",
    trigger: ".modal-footer button:contains(Confirm Redemption)",
    run: "click",
};

const cancelRedemption = [
    { content: "cancel", trigger: ".modal-footer button:contains(Cancel)", run: "click" },
    { content: "dialog is closed", trigger: "body:not(:has(.consign-card-popup))" },
];

registry.category("web_tour.tours").add("ConsignCardPopupQuantityTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.clickPartnerButton(),
            ProductScreen.clickCustomer("Consign Tour Customer"),
            ProductScreen.clickControlButton("Consignment"),

            // Default unit, rounding 0.01: buttons count pieces, not hundredths.
            click("Consign Tour Bottle", "plus", "1"),
            click("Consign Tour Bottle", "plus", "2"),
            click("Consign Tour Bottle", "plus", "3"),
            click("Consign Tour Bottle", "minus", "2"),

            // Decimals can still be typed, up to what is available, cleanly rounded.
            type("Consign Tour Beans", "2.3", "2.3"),
            click("Consign Tour Beans", "plus", "2.55"),
            click("Consign Tour Beans", "minus", "1.55"),
            type("Consign Tour Beans", "99", "2.55"),
            // Same corrected value twice in a row: the field must not keep "98".
            type("Consign Tour Beans", "98", "2.55"),
            type("Consign Tour Beans", "1.13", "1.13"),

            // A coarser unit keeps its own step.
            click("Consign Tour Six", "plus", "6"),
            click("Consign Tour Six", "plus", "12"),
            type("Consign Tour Six", "7", "6"),

            confirmRedemption,
            hasLine("Consign Tour Bottle", "2.00"),
            hasLine("Consign Tour Beans", "1.13"),
            hasLine("Consign Tour Six", "6.00"),
            Chrome.endTour(),
        ].flat(),
});

registry.category("web_tour.tours").add("ConsignCardPopupRemainingTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.clickPartnerButton(),
            ProductScreen.clickCustomer("Consign Tour Customer"),
            ProductScreen.clickControlButton("Consignment"),
            available("Consign Tour Bottle", "3"),
            available("Consign Tour Beans", "2.55"),
            type("Consign Tour Bottle", "2", "2"),
            type("Consign Tour Beans", "1.13", "1.13"),
            confirmRedemption,
            hasLine("Consign Tour Bottle", "2.00"),
            hasLine("Consign Tour Beans", "1.13"),

            // The same items again: only what the order does not redeem yet.
            ProductScreen.clickControlButton("Consignment"),
            available("Consign Tour Bottle", "1"),
            available("Consign Tour Beans", "1.42"),
            type("Consign Tour Bottle", "3", "1"),
            confirmRedemption,
            hasLine("Consign Tour Bottle", "1.00"),
            ProductScreen.clickControlButton("Consignment"),
            available("Consign Tour Beans", "1.42"),
            notListed("Consign Tour Bottle"),
            cancelRedemption,

            // Payment makes the server hold these quantities: not counted twice.
            ProductScreen.clickPayButton(),
            PaymentScreen.clickBack(),
            ProductScreen.isShown(),
            ProductScreen.clickControlButton("Consignment"),
            available("Consign Tour Beans", "1.42"),
            notListed("Consign Tour Bottle"),
            cancelRedemption,

            // Removing a line gives its quantity back, before and after a new hold.
            ProductScreen.clickLine("Consign Tour Bottle", lineQty("1.00")),
            ProductScreen.clickNumpad("⌫", "⌫"),
            Order.doesNotHaveLine({
                productName: "Consign Tour Bottle", quantity: lineQty("1.00"),
            }),
            ProductScreen.clickControlButton("Consignment"),
            available("Consign Tour Bottle", "1"),
            cancelRedemption,
            ProductScreen.clickPayButton(),
            PaymentScreen.clickBack(),
            ProductScreen.isShown(),
            ProductScreen.clickControlButton("Consignment"),
            available("Consign Tour Bottle", "1"),

            // Back to the quantities of the first hold, then pay.
            click("Consign Tour Bottle", "plus", "1"),
            confirmRedemption,
            hasLine("Consign Tour Bottle", "1.00"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickValidate(),
            ReceiptScreen.isShown(),
            Chrome.endTour(),
        ].flat(),
});

/** Redeem 1 bottle in the current order, which going to payment saves. */
const saveRedemptionDraft = [
    ProductScreen.clickPartnerButton(),
    ProductScreen.clickCustomer("Consign Tour Customer"),
    ProductScreen.clickControlButton("Consignment"),
    click("Consign Tour Bottle", "plus", "1"),
    confirmRedemption,
    ProductScreen.clickPayButton(),
    PaymentScreen.clickBack(),
    ProductScreen.isShown(),
].flat();

registry.category("web_tour.tours").add("ConsignCloseRegisterTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            saveRedemptionDraft,
            Chrome.createFloatingOrder(),
            saveRedemptionDraft,
            Chrome.clickMenuOption("Close Register"),
            Dialog.confirm("Close Register"),
            {
                content: "cancel all drafts",
                trigger: ".modal-footer button:contains(Cancel Orders)",
                run: "click",
                expectUnloadPage: true,
            },
            Chrome.startPoS(),
            { content: "the next session", trigger: ".modal button:contains(Open Register)" },
        ].flat(),
});

registry.category("web_tour.tours").add("ConsignLineNumpadTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.clickPartnerButton(),
            ProductScreen.clickCustomer("Consign Tour Customer"),
            ProductScreen.clickControlButton("Consignment"),
            type("Consign Tour Bottle", "2", "2"),
            type("Consign Tour Beans", "1.13", "1.13"),
            confirmRedemption,
            hasLine("Consign Tour Beans", "1.13"),

            // Quantity and price both make the server refuse the payment.
            Order.hasLine({ productName: "Consign Tour Bottle", withClass: ".selected" }),
            ProductScreen.clickNumpad("1"),
            Notification.has("cannot be changed with the numpad"),
            ProductScreen.clickNumpad("+/-", "Price", "5", "Qty"),
            Order.hasLine({
                productName: "Consign Tour Bottle", quantity: lineQty("2.00"), price: "0.00",
            }),

            // Two presses remove one line, not also the next one.
            ProductScreen.clickLine("Consign Tour Beans", lineQty("1.13")),
            ProductScreen.clickNumpad("⌫", "⌫"),
            Order.doesNotHaveLine({ productName: "Consign Tour Beans" }),
            {
                // No line is selected, so only a real keyboard can still do this.
                content: "press - on the keyboard",
                trigger: "body:not(:has(div.numpad))",
                run: async () => {
                    window.dispatchEvent(new KeyboardEvent("keyup", { key: "-", bubbles: true }));
                    await new Promise((resolve) => setTimeout(resolve, 500));
                },
            },
            { content: "no error", trigger: "body:not(:has(.modal))" },
            hasLine("Consign Tour Bottle", "2.00"),

            // An ordinary line of the same order still takes the numpad.
            ProductScreen.clickDisplayedProduct("Consign Tour Six"),
            ProductScreen.clickNumpad("1", "2"),
            hasLine("Consign Tour Six", "12.00"),
            ProductScreen.clickNumpad("⌫", "⌫", "⌫"),
            Order.doesNotHaveLine({ productName: "Consign Tour Six" }),

            ProductScreen.clickPayButton(),
            PaymentScreen.clickValidate(),
            ReceiptScreen.isShown(),
            Chrome.endTour(),
        ].flat(),
});

registry.category("web_tour.tours").add("ConsignScanAllInOrderTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            scan_barcode("044-consign-tour"),
            type("Consign Tour Bottle", "3", "3"),
            confirmRedemption,
            hasLine("Consign Tour Bottle", "3.00"),
            scan_barcode("044-consign-tour"),
            Notification.has("already in this order"),
            { content: "no empty dialog", trigger: "body:not(:has(.consign-card-popup))" },
            hasLine("Consign Tour Bottle", "3.00"),

            // Really used up is still reported as such.
            ProductScreen.clickPayButton(),
            PaymentScreen.clickValidate(),
            ReceiptScreen.clickNextOrder(),
            ProductScreen.isShown(),
            scan_barcode("044-consign-tour"),
            {
                content: "nothing left on the card",
                trigger: ".consign-card-popup:contains(No items left on this card.)",
            },
            cancelRedemption,
            Chrome.endTour(),
        ].flat(),
});
