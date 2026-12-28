/** @odoo-module */

import { Component, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { roundPrecision } from "@web/core/utils/numbers";

export class ConsignCardPopup extends Component {
    static template = "woow_loyalty_consign_pos.ConsignCardPopup";
    static components = { Dialog };
    static props = {
        cardData: Object,
        getPayload: Function,
        close: Function,
    };

    setup() {
        this.state = useState({
            lines: this.props.cardData.lines.map((line) => ({
                ...line,
                qty_to_redeem: 0,
            })),
        });
        // Text of the fields being edited, by line id. Every render writes the
        // fields again, which must not replace what is still being typed. Not in
        // the state: a render for each key would turn "2." into "2".
        this.typed = {};
    }

    get title() {
        return _t("Consignment Redemption - %s", this.props.cardData.program_name);
    }

    get subtitle() {
        const { card_code, partner_name } = this.props.cardData;
        return `${partner_name} / ${card_code}`;
    }

    get hasSelection() {
        return this.state.lines.some((l) => l.qty_to_redeem > 0);
    }

    _roundedQty(line, value) {
        const rounded = roundPrecision(value, line.uom_rounding || 1);
        return Math.max(0, Math.min(rounded, line.qty_available));
    }

    /**
     * The +/- buttons count whole units. The UoM rounding is only a precision
     * (0.01 for every default unit); it is the step only when it is coarser.
     */
    _buttonStep(line) {
        return Math.max(1, line.uom_rounding || 1);
    }

    /** "any" keeps typed decimals valid while the arrow keys still move by 1. */
    inputStep(line) {
        const step = this._buttonStep(line);
        return step > 1 ? step : "any";
    }

    fieldValue(line) {
        return this.typed[line.id] ?? line.qty_to_redeem;
    }

    increment(line) {
        this._useTyped(line);
        line.qty_to_redeem = this._roundedQty(
            line, line.qty_to_redeem + this._buttonStep(line)
        );
    }

    decrement(line) {
        this._useTyped(line);
        line.qty_to_redeem = this._roundedQty(
            line, line.qty_to_redeem - this._buttonStep(line)
        );
    }

    typeQty(line, ev) {
        // An unfinished number such as "-" reads as empty.
        if (!ev.target.validity.badInput) {
            this.typed[line.id] = ev.target.value;
        }
    }

    _useTyped(line) {
        if (line.id in this.typed) {
            const value = Number.parseFloat(this.typed[line.id]) || 0;
            delete this.typed[line.id];
            line.qty_to_redeem = this._roundedQty(line, value);
        }
    }

    /** Leaving the field shows the quantity that is really used. */
    setQty(line, ev) {
        this.typeQty(line, ev);
        this._useTyped(line);
        // No re-render happens when the corrected quantity equals the previous
        // one, so the field would keep showing the refused number.
        ev.target.value = line.qty_to_redeem;
    }

    confirm() {
        this.state.lines.forEach((line) => this._useTyped(line));
        const selectedLines = this.state.lines
            .filter((l) => l.qty_to_redeem > 0)
            .map((l) => ({
                consign_line_id: l.id,
                product_id: l.product_id,
                product_name: l.product_name,
                qty_redeemed: l.qty_to_redeem,
                unit_price: l.unit_price,
            }));
        if (selectedLines.length === 0) {
            return;
        }
        this.props.getPayload({
            card_id: this.props.cardData.card_id,
            lines: selectedLines,
        });
        this.props.close();
    }
}
