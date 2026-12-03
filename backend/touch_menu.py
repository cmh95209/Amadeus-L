"""Trust floors and prompt actions for Natural touch menu gestures."""

from dataclasses import dataclass

# --- TUNABLES ---------------------------------------------------------------
MENU_PREFIX = "menu:"
FREE = 0
FAMILIAR = 60
CLOSE = 80
TRUSTED = 85
SPECIAL = 99
HIDDEN_TRUST = 110
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MenuItem:
    min_trust: int
    quick_action: str
    hold_action: str


MENU_ITEMS = {
    "hair_ruffle": MenuItem(FAMILIAR, "ruffled your hair",
                                     "smoothed your hair down"),
    "nose": MenuItem(FAMILIAR, "booped your nose",
                              "kept a fingertip on your nose"),
    "cheek_pinch": MenuItem(CLOSE, "pinched your cheek",
                                  "gently stretched your cheek"),
    "face_wipe": MenuItem(CLOSE, "wiped something off your face",
                                "slowly wiped your cheek with their thumb"),
    "lean_in": MenuItem(TRUSTED, "leaned in close to your face",
                                "gazed into your eyes"),
    "cheek_cup": MenuItem(SPECIAL, "cupped your cheek",
                                  "held your face in both hands"),
    "hair_tuck": MenuItem(SPECIAL, "tucked your hair behind your ear",
                                  "rested their hand by your ear"),
    "forehead_touch": MenuItem(SPECIAL, "touched their forehead to yours",
                                       "rested their forehead on yours"),
    "forehead_kiss": MenuItem(SPECIAL, "kissed your forehead",
                                      "gave your forehead a long kiss"),
    "cheek_kiss": MenuItem(SPECIAL, "kissed your cheek",
                                   "lingered on a kiss to your cheek"),
    "jaw_trace": MenuItem(HIDDEN_TRUST, "traced your jawline",
                                       "slowly traced your jawline"),
    "lips_trace": MenuItem(HIDDEN_TRUST, "traced your lips with a finger",
                                        "slowly traced your lips"),
    "lips_kiss": MenuItem(HIDDEN_TRUST, "kissed your lips",
                                       "gave your lips a deep, lingering kiss"),
    "ear": MenuItem(HIDDEN_TRUST, "kissed behind your ear",
                                 "whispered close to your ear"),
    "tie": MenuItem(FREE, "straightened your tie",
                         "carefully adjusted your tie"),
    "hug": MenuItem(SPECIAL, "gave you a quick hug",
                            "held you in a full embrace"),
    "side_hug": MenuItem(SPECIAL, "hugged you from the side",
                                 "kept their arm round your side"),
    "shoulder_lean": MenuItem(SPECIAL, "let you lean on their shoulder",
                                      "let you rest your head on their shoulder"),
    "upper_back": MenuItem(SPECIAL, "patted your upper back",
                                   "rubbed your upper back"),
    "breasts_front": MenuItem(HIDDEN_TRUST, "touched your breasts",
                                           "sensually caressed your breasts"),
    "bra_strap": MenuItem(HIDDEN_TRUST, "snapped your bra strap",
                                       "played with your bra strap"),
    "neck_kiss": MenuItem(HIDDEN_TRUST, "kissed your neck",
                                       "nuzzled your neck"),
    "heart": MenuItem(HIDDEN_TRUST, "put their hand over your heart",
                                   "felt your heartbeat through your chest"),
    "back_hug": MenuItem(HIDDEN_TRUST, "hugged you from behind with your back against them",
                                      "held you from behind with your back against them"),
    "spine": MenuItem(HIDDEN_TRUST, "traced down your spine",
                                   "slowly traced down your spine"),
    "sleeve": MenuItem(FREE, "tugged your sleeve",
                            "held on to your sleeve"),
    "high_five": MenuItem(FREE, "high-fived your palm",
                               "pressed their palm to yours"),
    "fist_bump": MenuItem(FAMILIAR, "bumped your fist",
                                   "pressed their fist to yours"),
    "fingers": MenuItem(SPECIAL, "laced their fingers with yours",
                                "held your hand, fingers interlaced"),
    "hand_kiss": MenuItem(SPECIAL, "kissed the back of your hand",
                                  "lingered on a kiss to your hand"),
    "link_arms": MenuItem(SPECIAL, "linked arms with you",
                                  "walked arm in arm with you"),
    "hand_to_cheek": MenuItem(SPECIAL, "brought your hand to their cheek",
                                      "held your hand against their cheek"),
    "waist_arm": MenuItem(SPECIAL, "put their arm round your waist",
                                  "kept their arm round your waist"),
    "lower_back": MenuItem(HIDDEN_TRUST, "put a hand on your lower back",
                                        "kept their hand on your lower back"),
    "pull_close": MenuItem(HIDDEN_TRUST, "pulled you in by the waist",
                                        "held you against them by the waist"),
    "knee": MenuItem(HIDDEN_TRUST, "put a hand on your knee",
                                  "kept their hand on your knee"),
    "lower_thigh": MenuItem(HIDDEN_TRUST, "touched your lower thigh",
                                         "stroked along your lower thigh"),
    "thigh": MenuItem(HIDDEN_TRUST, "brushed your thigh",
                                   "caressed your thigh"),
    "inner_thigh": MenuItem(HIDDEN_TRUST, "brushed your inner thigh",
                                         "caressed your inner thigh"),
    "lap_pillow": MenuItem(HIDDEN_TRUST, "let you rest your head on their lap",
                                        "stroked your hair as you rested on their lap"),
}


def item_for_spot(spot):
    if spot.startswith(MENU_PREFIX):
        return MENU_ITEMS.get(spot[len(MENU_PREFIX):])
    return None


class LockedMenuItem(ValueError):
    """The current trust is below the menu gesture's floor."""
