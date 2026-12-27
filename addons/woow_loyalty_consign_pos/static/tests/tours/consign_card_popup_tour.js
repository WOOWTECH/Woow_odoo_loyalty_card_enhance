import * as Chrome from "@point_of_sale/../tests/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/tours/utils/dialog_util";
import * as Order from "@point_of_sale/../tests/tours/utils/generic_components/order_widget_util";
import * as ProductScreen from "@point_of_sale/../tests/tours/utils/product_screen_util";
import { registry } from "@web/core/registry";

const row = (name) => `.consign-card-popup tbody tr:contains("${name}")`;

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
        { content: `${name} becomes ${expected}`, trigger: `${row(name)} input:value("${expected}")` },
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

            {
                content: "confirm the redemption",
                trigger: ".modal-footer button:contains(Confirm Redemption)",
                run: "click",
            },
            Order.hasLine({ productName: "Consign Tour Bottle", quantity: "2.00" }),
            Order.hasLine({ productName: "Consign Tour Beans", quantity: "1.13" }),
            Order.hasLine({ productName: "Consign Tour Six", quantity: "6.00" }),
            Chrome.endTour(),
        ].flat(),
});
