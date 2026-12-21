"""Probabilité d'un contrat selon le moteur, et écart théorique avec le prix du marché (aucun ordre, aucune mise)."""
import math

from scipy.stats import norm

VOLUME_MIN = 100  # contrats déjà échangés, pour écarter les prix sans vrai marché
SEUIL = 0.08  # écart net minimal pour qu'un signal entre dans la simulation, fixé avant toute mesure


def contract_prob(mu, sd, floor=None, cap=None, observed=None):
    """P(max officiel dans le contrat). Kalshi : floor seul = « > floor » ; cap seul = « < cap » ; les deux = bornes incluses.

    observed : max déjà relevé aujourd'hui. Le max final ne peut pas être plus bas, on tronque la loi."""
    lo = -math.inf if floor is None else (floor + 0.5 if cap is None else floor - 0.5)
    hi = math.inf if cap is None else (cap - 0.5 if floor is None else cap + 0.5)
    base = 0.0
    if observed is not None:
        cut = round(observed) - 0.5
        base = norm.cdf((cut - mu) / sd)
        if base > 0.999:  # le relevé dépasse nettement la prévision : tout le poids sur la valeur observée
            return float(lo <= round(observed) <= hi)
        lo, hi = max(lo, cut), max(hi, cut)
    return float((norm.cdf((hi - mu) / sd) - norm.cdf((lo - mu) / sd)) / (1 - base))


def fee(price):
    """Frais Kalshi standard par contrat, avant arrondi : 7 % × p × (1 - p)."""
    return 0.07 * price * (1 - price)


def gaps(p, bid, ask):
    """Écart net par contrat de 1 $, selon le moteur, côté OUI (achat à ask) et côté NON (achat à 1 - bid)."""
    yes = p - ask - fee(ask) if ask and 0 < ask < 1 else None
    no = (1 - p) - (1 - bid) - fee(1 - bid) if bid and 0 < bid < 1 else None
    return yes, no


def signal(p, bid, ask, seuil=SEUIL):
    yes, no = gaps(p, bid, ask)
    best = max(((g, s) for g, s in ((yes, "OUI"), (no, "NON")) if g is not None), default=(None, None))
    return {"cote": best[1], "ecart": best[0]} if best[0] is not None and best[0] >= seuil else None
