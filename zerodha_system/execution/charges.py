"""
Zerodha equity charge calculator — rates current as of FY 2025-26 (post Budget 2024).
"""

STCG_RATE = 0.20  # Short-term capital gains tax rate (Budget 2024, effective Jul 23 2024)


def calculate_charges(entry_price: float, exit_price: float,
                      quantity: int, trade_type: str) -> dict:
    """
    Calculate all-in Zerodha charges for a completed NSE equity trade.
    trade_type: "INTRADAY" (MIS) or anything else treated as delivery (CNC).
    """
    buy_value = entry_price * quantity
    sell_value = exit_price * quantity
    turnover = buy_value + sell_value
    is_intraday = (trade_type == "INTRADAY")

    # Brokerage: 0.03% per side capped at ₹20; delivery = ₹0
    brokerage = (
        min(20.0, buy_value * 0.0003) + min(20.0, sell_value * 0.0003)
        if is_intraday else 0.0
    )

    # STT: intraday 0.025% on sell only; delivery 0.1% on both sides
    stt = sell_value * 0.00025 if is_intraday else turnover * 0.001

    # NSE exchange transaction charges: 0.00335% of turnover
    exchange_charges = turnover * 0.0000335

    # SEBI turnover charges: ₹10 per crore
    sebi_charges = turnover * 0.000001

    # Stamp duty on buy side: 0.003% intraday, 0.015% delivery
    stamp_duty = buy_value * (0.00003 if is_intraday else 0.00015)

    # GST 18% on brokerage + exchange charges + SEBI charges
    gst = (brokerage + exchange_charges + sebi_charges) * 0.18

    # DP charges: ₹13.5 + 18% GST = ₹15.93 per scrip on delivery sell
    dp_charges = 15.93 if not is_intraday else 0.0

    total = brokerage + stt + exchange_charges + sebi_charges + stamp_duty + gst + dp_charges

    return {
        "brokerage": round(brokerage, 2),
        "stt": round(stt, 2),
        "exchange_charges": round(exchange_charges, 2),
        "sebi_charges": round(sebi_charges, 4),
        "stamp_duty": round(stamp_duty, 2),
        "gst": round(gst, 2),
        "dp_charges": round(dp_charges, 2),
        "total_charges": round(total, 2),
    }


def calculate_net(gross_pnl: float, charges: dict, trade_type: str) -> dict:
    """
    Returns PnL breakdown: gross → after charges → after tax.

    Delivery: STCG @ 20% on net profit (Budget 2024).
    Intraday: speculative business income — no fixed rate applied, user's slab applies.
    """
    total_charges = charges["total_charges"]
    net_after_charges = round(gross_pnl - total_charges, 2)
    is_intraday = (trade_type == "INTRADAY")

    if not is_intraday and net_after_charges > 0:
        tax = round(net_after_charges * STCG_RATE, 2)
        net_after_tax = round(net_after_charges - tax, 2)
        tax_note = f"STCG {int(STCG_RATE * 100)}%"
    elif is_intraday and net_after_charges > 0:
        tax = 0.0
        net_after_tax = net_after_charges
        tax_note = "Speculative*"  # slab rate — user must calculate
    else:
        tax = 0.0
        net_after_tax = net_after_charges
        tax_note = "No tax (loss)"

    return {
        "gross_pnl": round(gross_pnl, 2),
        "total_charges": total_charges,
        "net_after_charges": net_after_charges,
        "tax": tax,
        "tax_note": tax_note,
        "net_after_tax": net_after_tax,
    }


def calculate_breakeven(entry_price: float, quantity: int, trade_type: str) -> float:
    """
    Calculates the exit price required to achieve net-zero P&L after all charges.
    Accounts for STT (0.1% sell-side for delivery), brokerage, GST, and DP charges.
    Expert Review: Adjust for STT asymmetry in delivery trades.
    """
    is_intraday = (trade_type == "INTRADAY")
    
    # 0.1% STT on sell side for delivery + 0.1% STT on buy side (round-trip 0.2% total)
    # Plus brokerage, exchange charges, and DP charges
    if is_intraday:
        # MIS: ~0.08% cost
        return round(entry_price * 1.0008, 2)
    else:
        # CNC: ~0.25% cost + DP charge
        # Breakeven = Entry * (1 + round_trip_charges) + (fixed_fees / quantity)
        # 0.1% STT Buy + 0.1% STT Sell + 0.0335% Exchange + GST
        return round((entry_price * 1.0025) + (16.0 / quantity if quantity > 0 else 0), 2)
