"""
chennai_seed.py -- the CURATED Chennai landmark table.

PROVENANCE WARNING — READ THIS BEFORE USING THE DATA
---------------------------------------------------
The entries below are real, publicly known Chennai institutions (hospitals,
schools, bus terminuses, parks, railway stations, ...) written down by the team
from public knowledge.  They were NOT scraped from any service and are NOT
survey data:

    * coordinates are LOCALITY-LEVEL APPROXIMATIONS, typically accurate to
      about +/- 0.3-1.0 km, and are suitable for demonstrating a GIS user
      interface and for spatial-index experiments;
    * they are NOT suitable for navigation, emergency response or any
      decision that affects people;
    * the EV-charging entries are the least certain curated category: they are
      indicative hub locations near well-known malls, IT parks and transport
      hubs, and are labelled as such in their description.

Every generated (non-curated) POI lives in build_chennai_dataset.py and is
tagged `source_type = "generated"`.

Nothing in this file is random: the tables are literal data, so regenerating
the dataset always produces byte-identical output.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


# ======================================================================
# Localities -- the geographic skeleton of the dataset
# ======================================================================
# region is one of: North, Central, South, West, IT Corridor, Suburbs

@dataclass(frozen=True)
class Locality:
    key: str
    name: str
    latitude: float
    longitude: float
    region: str


LOCALITIES: dict[str, Locality] = {}


def _locality(key: str, name: str, latitude: float, longitude: float, region: str) -> None:
    LOCALITIES[key] = Locality(key, name, latitude, longitude, region)


# --- Central Chennai --------------------------------------------------
_locality("george_town", "George Town / Broadway", 13.0878, 80.2785, "Central")
_locality("egmore", "Egmore", 13.0732, 80.2609, "Central")
_locality("chepauk", "Chepauk", 13.0680, 80.2780, "Central")
_locality("triplicane", "Triplicane", 13.0515, 80.2747, "Central")
_locality("nungambakkam", "Nungambakkam", 13.0569, 80.2426, "Central")
_locality("gopalapuram", "Gopalapuram", 13.0475, 80.2570, "Central")
_locality("teynampet", "Teynampet", 13.0400, 80.2470, "Central")
_locality("t_nagar", "T. Nagar", 13.0418, 80.2341, "Central")
_locality("mylapore", "Mylapore", 13.0339, 80.2619, "Central")
_locality("alwarpet", "Alwarpet", 13.0300, 80.2500, "Central")
_locality("santhome", "Santhome", 13.0330, 80.2700, "Central")
_locality("nandanam", "Nandanam", 13.0280, 80.2400, "Central")
_locality("ra_puram", "R.A. Puram", 13.0280, 80.2600, "Central")
_locality("kotturpuram", "Kotturpuram", 13.0100, 80.2430, "Central")
_locality("purasawalkam", "Purasawalkam", 13.0900, 80.2500, "Central")
_locality("kilpauk", "Kilpauk", 13.0860, 80.2400, "Central")
_locality("chetpet", "Chetpet", 13.0700, 80.2400, "Central")
_locality("aminjikarai", "Aminjikarai", 13.0700, 80.2350, "Central")
_locality("shenoy_nagar", "Shenoy Nagar", 13.0800, 80.2200, "Central")
_locality("ayanavaram", "Ayanavaram", 13.0900, 80.2300, "Central")

# --- North Chennai ----------------------------------------------------
_locality("perambur", "Perambur", 13.1110, 80.2420, "North")
_locality("kolathur", "Kolathur", 13.1240, 80.2210, "North")
_locality("villivakkam", "Villivakkam", 13.1080, 80.2000, "North")
_locality("royapuram", "Royapuram", 13.1165, 80.2960, "North")
_locality("tondiarpet", "Tondiarpet", 13.1143, 80.2947, "North")
_locality("washermanpet", "Washermanpet", 13.1136, 80.2919, "North")
_locality("thiruvottiyur", "Thiruvottiyur", 13.1600, 80.3000, "North")
_locality("ennore", "Ennore", 13.2267, 80.3282, "North")
_locality("manali", "Manali", 13.1667, 80.2667, "North")
_locality("madhavaram", "Madhavaram", 13.1400, 80.2400, "North")

# --- West Chennai -----------------------------------------------------
_locality("anna_nagar", "Anna Nagar", 13.0850, 80.2101, "West")
_locality("mogappair", "Mogappair", 13.0860, 80.1760, "West")
_locality("ambattur", "Ambattur", 13.1143, 80.1548, "West")
_locality("avadi", "Avadi", 13.1147, 80.1018, "West")
_locality("koyambedu", "Koyambedu", 13.0690, 80.1940, "West")
_locality("vadapalani", "Vadapalani", 13.0502, 80.2120, "West")
_locality("kodambakkam", "Kodambakkam", 13.0480, 80.2170, "West")
_locality("ashok_nagar", "Ashok Nagar", 13.0350, 80.2120, "West")
_locality("kk_nagar", "K.K. Nagar", 13.0380, 80.2050, "West")
_locality("porur", "Porur", 13.0382, 80.1565, "West")
_locality("maduravoyal", "Maduravoyal", 13.0600, 80.1600, "West")
_locality("poonamallee", "Poonamallee", 13.0478, 80.0946, "West")
_locality("ramapuram", "Ramapuram", 12.9900, 80.1900, "West")
_locality("nandambakkam", "Nandambakkam", 12.9760, 80.1920, "West")
_locality("alandur", "Alandur", 12.9950, 80.2030, "West")
_locality("ekkaduthangal", "Ekkaduthangal", 13.0200, 80.2100, "West")
_locality("chembarambakkam", "Chembarambakkam", 13.0060, 80.0600, "West")

# --- South Chennai ----------------------------------------------------
_locality("saidapet", "Saidapet", 13.0240, 80.2230, "South")
_locality("guindy", "Guindy", 13.0067, 80.2206, "South")
_locality("adyar", "Adyar", 13.0012, 80.2565, "South")
_locality("besant_nagar", "Besant Nagar", 12.9987, 80.2691, "South")
_locality("thiruvanmiyur", "Thiruvanmiyur", 12.9830, 80.2604, "South")
_locality("velachery", "Velachery", 12.9815, 80.2180, "South")
_locality("taramani", "Taramani", 12.9900, 80.2450, "South")
_locality("manapakkam", "Manapakkam", 12.9760, 80.1650, "South")
_locality("meenambakkam", "Meenambakkam", 12.9810, 80.1760, "South")
_locality("nanganallur", "Nanganallur", 12.9800, 80.1550, "South")
_locality("chromepet", "Chromepet", 12.9516, 80.1462, "South")
_locality("pallavaram", "Pallavaram", 12.9675, 80.1490, "South")
_locality("tambaram", "Tambaram", 12.9249, 80.1000, "South")
_locality("madipakkam", "Madipakkam", 12.9620, 80.1960, "South")
_locality("vandalur", "Vandalur", 12.8800, 80.0900, "South")
_locality("kilambakkam", "Kilambakkam", 12.8650, 80.0800, "South")

# --- IT corridor (south-east) -----------------------------------------
_locality("perungudi", "Perungudi", 12.9600, 80.2460, "IT Corridor")
_locality("sholinganallur", "Sholinganallur", 12.9010, 80.2280, "IT Corridor")
_locality("perumbakkam", "Perumbakkam", 12.9050, 80.2350, "IT Corridor")
_locality("kelambakkam", "Kelambakkam", 12.7900, 80.2250, "IT Corridor")


# ======================================================================
# Curated POIs
# ======================================================================
# (name, category, locality key, latitude, longitude, description)

CURATED_POIS: list[tuple[str, str, str, float, float, str]] = [
    # ------------------------------------------------------------------
    # HOSPITALS
    # ------------------------------------------------------------------
    ("Rajiv Gandhi Government General Hospital", "hospital", "george_town", 13.0815, 80.2750,
     "Large government multi-specialty hospital near Park Town."),
    ("Stanley Medical College Hospital", "hospital", "royapuram", 13.1075, 80.2937,
     "Government teaching hospital in Royapuram."),
    ("Kilpauk Medical College Hospital", "hospital", "kilpauk", 13.0860, 80.2400,
     "Government medical college hospital on Poonamallee High Road."),
    ("Royapettah Government Hospital", "hospital", "gopalapuram", 13.0550, 80.2680,
     "Government district hospital in Royapettah."),
    ("Government Multi Super Speciality Hospital, Omandurar", "hospital", "chepauk", 13.0700, 80.2760,
     "Government super-specialty hospital near the Omandurar estate."),
    ("Apollo Hospitals, Greams Road", "hospital", "nungambakkam", 13.0569, 80.2450,
     "Private multi-specialty hospital on Greams Road."),
    ("Fortis Malar Hospital", "hospital", "adyar", 13.0050, 80.2560,
     "Private multi-specialty hospital in Adyar."),
    ("MIOT International", "hospital", "manapakkam", 12.9890, 80.1690,
     "Private multi-specialty hospital in Manapakkam."),
    ("Sri Ramachandra Medical Centre", "hospital", "porur", 13.0380, 80.1570,
     "Large private teaching hospital in Porur."),
    ("Vijaya Hospital", "hospital", "vadapalani", 13.0500, 80.2130,
     "Private multi-specialty hospital in Vadapalani."),
    ("Kauvery Hospital", "hospital", "alwarpet", 13.0310, 80.2510,
     "Private multi-specialty hospital in Alwarpet."),
    ("Global Health City", "hospital", "perumbakkam", 12.9050, 80.2350,
     "Private multi-specialty hospital near Perumbakkam."),
    ("Dr. Rela Institute and Medical Centre", "hospital", "chromepet", 12.9470, 80.1400,
     "Private multi-specialty hospital on the GST Road."),
    ("Cancer Institute (WIA), Adyar", "hospital", "adyar", 13.0010, 80.2500,
     "Specialty cancer treatment and research institute."),
    ("Sankara Nethralaya", "hospital", "nungambakkam", 13.0570, 80.2430,
     "Specialty eye hospital in Nungambakkam."),
    ("Sundaram Medical Foundation", "hospital", "anna_nagar", 13.0880, 80.2120,
     "Private multi-specialty hospital in Anna Nagar."),
    ("Billroth Hospitals", "hospital", "shenoy_nagar", 13.0800, 80.2200,
     "Private multi-specialty hospital in Shenoy Nagar."),
    ("Madras Medical Mission Hospital", "hospital", "mogappair", 13.0880, 80.1780,
     "Private multi-specialty hospital in Mogappair."),
    ("Chettinad Super Speciality Hospital", "hospital", "kelambakkam", 12.7900, 80.2250,
     "Private multi-specialty hospital in Kelambakkam."),
    ("Voluntary Health Services", "hospital", "taramani", 12.9900, 80.2450,
     "Non-profit multi-specialty hospital in Taramani."),
    ("Government Hospital, Tambaram", "hospital", "tambaram", 12.9250, 80.1050,
     "Government district hospital serving Tambaram."),
    ("Government Hospital of Thoracic Medicine, Tambaram", "hospital", "tambaram", 12.9300, 80.0950,
     "Government specialty hospital for respiratory disease."),
    ("ESI Hospital, K.K. Nagar", "hospital", "kk_nagar", 13.0380, 80.2050,
     "Employees' State Insurance hospital in K.K. Nagar."),
    ("ESI Hospital, Ayanavaram", "hospital", "ayanavaram", 13.0900, 80.2300,
     "Employees' State Insurance hospital in Ayanavaram."),
    ("Apollo Children's Hospital, Thousand Lights", "hospital", "gopalapuram", 13.0500, 80.2570,
     "Paediatric specialty hospital near Thousand Lights."),

    # ------------------------------------------------------------------
    # SCHOOLS
    # ------------------------------------------------------------------
    ("Padma Seshadri Bala Bhavan, Nungambakkam", "school", "nungambakkam", 13.0560, 80.2380,
     "Well-known private senior secondary school."),
    ("DAV Senior Secondary School, Anna Nagar", "school", "anna_nagar", 13.0870, 80.2080,
     "Private senior secondary school in Anna Nagar."),
    ("Kendriya Vidyalaya, IIT Madras", "school", "adyar", 13.0100, 80.2360,
     "Central government school on the IIT Madras campus."),
    ("Vidya Mandir Senior Secondary School", "school", "mylapore", 13.0320, 80.2620,
     "Private senior secondary school in Mylapore."),
    ("PSBB Senior Secondary School, Nungambakkam", "school", "nungambakkam", 13.0580, 80.2400,
     "Private senior secondary school in Nungambakkam."),
    ("Chettinad Vidyashram", "school", "ra_puram", 13.0280, 80.2600,
     "Private senior secondary school in R.A. Puram."),
    ("Sishya School", "school", "adyar", 13.0030, 80.2580,
     "Private school in Adyar."),
    ("St. Bede's Anglo Indian Higher Secondary School", "school", "santhome", 13.0330, 80.2710,
     "Old established school in Santhome."),
    ("St. Michael's Academy", "school", "adyar", 13.0020, 80.2530,
     "Private senior secondary school in Adyar."),
    ("Chennai Public School, Anna Nagar", "school", "anna_nagar", 13.0900, 80.2150,
     "Private school in Anna Nagar."),
    ("Maharishi Vidya Mandir, Chetpet", "school", "chetpet", 13.0710, 80.2430,
     "Private senior secondary school in Chetpet."),
    ("Sri Sankara Senior Secondary School, Adyar", "school", "adyar", 13.0060, 80.2550,
     "Private senior secondary school in Adyar."),
    ("Asan Memorial Senior Secondary School", "school", "kilpauk", 13.0850, 80.2430,
     "Private senior secondary school near Kilpauk."),
    ("DAV Boys Senior Secondary School, Gopalapuram", "school", "gopalapuram", 13.0480, 80.2560,
     "Private senior secondary school in Gopalapuram."),
    ("Sri Ramakrishna Mission Higher Secondary School", "school", "t_nagar", 13.0420, 80.2350,
     "Mission-run senior secondary school in T. Nagar."),
    ("Modern Senior Secondary School, Nanganallur", "school", "nanganallur", 12.9800, 80.1550,
     "Private senior secondary school in Nanganallur."),
    ("Velammal Matriculation Higher Secondary School, Ambattur", "school", "ambattur", 13.1150, 80.1560,
     "Private senior secondary school in Ambattur."),
    ("Vivekananda Vidyalaya, K.K. Nagar", "school", "kk_nagar", 13.0390, 80.2060,
     "Private senior secondary school in K.K. Nagar."),
    ("Kendriya Vidyalaya, Tambaram", "school", "tambaram", 12.9260, 80.1000,
     "Central government school in Tambaram."),
    ("Government Girls Higher Secondary School, Triplicane", "school", "triplicane", 13.0520, 80.2750,
     "State government school in Triplicane."),
    ("Kendriya Vidyalaya, Avadi", "school", "avadi", 13.1150, 80.1020,
     "Central government school in Avadi."),

    # ------------------------------------------------------------------
    # POLICE STATIONS  (locality-level approximations)
    # ------------------------------------------------------------------
    ("T. Nagar Police Station", "police_station", "t_nagar", 13.0418, 80.2341, "City police station."),
    ("Mylapore Police Station", "police_station", "mylapore", 13.0339, 80.2619, "City police station."),
    ("Adyar Police Station", "police_station", "adyar", 13.0012, 80.2565, "City police station."),
    ("Anna Nagar Police Station", "police_station", "anna_nagar", 13.0850, 80.2101, "City police station."),
    ("Velachery Police Station", "police_station", "velachery", 12.9815, 80.2180, "City police station."),
    ("Tambaram Police Station", "police_station", "tambaram", 12.9249, 80.1000, "City police station."),
    ("Guindy Police Station", "police_station", "guindy", 13.0067, 80.2206, "City police station."),
    ("Egmore Police Station", "police_station", "egmore", 13.0732, 80.2609, "City police station."),
    ("Triplicane Police Station", "police_station", "triplicane", 13.0515, 80.2747, "City police station."),
    ("Royapuram Police Station", "police_station", "royapuram", 13.1165, 80.2960, "City police station."),
    ("Washermanpet Police Station", "police_station", "washermanpet", 13.1136, 80.2919, "City police station."),
    ("Kodambakkam Police Station", "police_station", "kodambakkam", 13.0480, 80.2170, "City police station."),
    ("Saidapet Police Station", "police_station", "saidapet", 13.0240, 80.2230, "City police station."),
    ("Ambattur Police Station", "police_station", "ambattur", 13.1143, 80.1548, "City police station."),
    ("Avadi Police Station", "police_station", "avadi", 13.1147, 80.1018, "City police station."),
    ("Tondiarpet Police Station", "police_station", "tondiarpet", 13.1143, 80.2947, "City police station."),
    ("Perambur Police Station", "police_station", "perambur", 13.1110, 80.2420, "City police station."),
    ("Nungambakkam Police Station", "police_station", "nungambakkam", 13.0569, 80.2426, "City police station."),
    ("Besant Nagar Police Station", "police_station", "besant_nagar", 12.9987, 80.2691, "City police station."),
    ("Sholinganallur Police Station", "police_station", "sholinganallur", 12.9010, 80.2280, "City police station."),
    ("Pallavaram Police Station", "police_station", "pallavaram", 12.9675, 80.1490, "City police station."),
    ("Chromepet Police Station", "police_station", "chromepet", 12.9516, 80.1462, "City police station."),
    ("Porur Police Station", "police_station", "porur", 13.0382, 80.1565, "City police station."),
    ("Ennore Police Station", "police_station", "ennore", 13.2267, 80.3282, "City police station."),
    ("Thiruvottiyur Police Station", "police_station", "thiruvottiyur", 13.1600, 80.3000, "City police station."),
    ("Kilpauk Police Station", "police_station", "kilpauk", 13.0867, 80.2405, "City police station."),
    ("Vadapalani Police Station", "police_station", "vadapalani", 13.0502, 80.2120, "City police station."),
    ("Thiruvanmiyur Police Station", "police_station", "thiruvanmiyur", 12.9830, 80.2604, "City police station."),

    # ------------------------------------------------------------------
    # BUS STOPS / TERMINUSES
    # ------------------------------------------------------------------
    ("Chennai Mofussil Bus Terminus (CMBT), Koyambedu", "bus_stop", "koyambedu", 13.0690, 80.1940,
     "Main inter-city bus terminus."),
    ("Broadway Bus Terminus", "bus_stop", "george_town", 13.0900, 80.2900, "City bus terminus in Broadway."),
    ("T. Nagar Bus Terminus", "bus_stop", "t_nagar", 13.0425, 80.2346, "City bus terminus in T. Nagar."),
    ("Adyar Bus Terminus", "bus_stop", "adyar", 13.0019, 80.2570, "City bus terminus in Adyar."),
    ("Tambaram Bus Terminus", "bus_stop", "tambaram", 12.9256, 80.1005, "City and mofussil bus terminus."),
    ("Kilambakkam Bus Terminus", "bus_stop", "kilambakkam", 12.8650, 80.0800, "New south-bound mofussil bus terminus."),
    ("Vadapalani Bus Stop", "bus_stop", "vadapalani", 13.0509, 80.2125, "Major city bus stop."),
    ("Guindy Bus Stop", "bus_stop", "guindy", 13.0074, 80.2211, "Major city bus stop on Anna Salai."),
    ("Anna Square Bus Stop", "bus_stop", "teynampet", 13.0420, 80.2460, "Major city bus stop on Anna Salai."),
    ("Saidapet Bus Stand", "bus_stop", "saidapet", 13.0247, 80.2235, "City bus stand."),
    ("Velachery Bus Terminus", "bus_stop", "velachery", 12.9822, 80.2185, "City bus terminus in Velachery."),
    ("Thiruvanmiyur Bus Stop", "bus_stop", "thiruvanmiyur", 12.9837, 80.2609, "City bus stop on ECR."),
    ("Ambattur Bus Terminus", "bus_stop", "ambattur", 13.1150, 80.1553, "City bus terminus in Ambattur."),
    ("Avadi Bus Stand", "bus_stop", "avadi", 13.1154, 80.1023, "City bus stand in Avadi."),
    ("Chromepet Bus Stop", "bus_stop", "chromepet", 12.9523, 80.1467, "City bus stop on GST Road."),
    ("Pallavaram Bus Stop", "bus_stop", "pallavaram", 12.9682, 80.1495, "City bus stop on GST Road."),
    ("Perambur Bus Stand", "bus_stop", "perambur", 13.1117, 80.2425, "City bus stand in Perambur."),
    ("Mint Bus Stop", "bus_stop", "george_town", 13.0880, 80.2800, "City bus stop in George Town."),
    ("High Court Bus Stop", "bus_stop", "george_town", 13.0860, 80.2830, "City bus stop near the High Court."),
    ("Central Station Bus Stop", "bus_stop", "george_town", 13.0820, 80.2760, "City bus stop at Central railway station."),
    ("Airport Bus Stop", "bus_stop", "meenambakkam", 12.9810, 80.1760, "City bus stop serving the airport."),
    ("Sholinganallur Bus Stop", "bus_stop", "sholinganallur", 12.9017, 80.2285, "City bus stop on OMR."),
    ("Ennore Bus Stand", "bus_stop", "ennore", 13.2274, 80.3287, "City bus stand in Ennore."),
    ("Madhavaram Bus Terminus", "bus_stop", "madhavaram", 13.1400, 80.2400, "City bus terminus in Madhavaram."),
    ("Porur Bus Stop", "bus_stop", "porur", 13.0389, 80.1570, "City bus stop on the Mount-Poonamallee Road."),
    ("Anna Nagar West Bus Stop", "bus_stop", "anna_nagar", 13.0850, 80.2050, "City bus stop in Anna Nagar."),

    # ------------------------------------------------------------------
    # PARKS / OPEN SPACES
    # ------------------------------------------------------------------
    ("Semmozhi Poonga", "park", "teynampet", 13.0480, 80.2580, "Botanical garden on Cathedral Road."),
    ("Guindy National Park", "park", "guindy", 13.0040, 80.2280, "Protected urban national park."),
    ("Arignar Anna Zoological Park, Vandalur", "park", "vandalur", 12.8800, 80.0900, "Large zoological park."),
    ("Anna Nagar Tower Park", "park", "anna_nagar", 13.0850, 80.2100, "Neighbourhood park around Anna Nagar Tower."),
    ("Nageswara Rao Park", "park", "mylapore", 13.0330, 80.2600, "Neighbourhood park in Mylapore."),
    ("Chetpet Eco Park", "park", "chetpet", 13.0700, 80.2400, "Lake-side eco park in Chetpet."),
    ("Shenoy Nagar Park", "park", "shenoy_nagar", 13.0810, 80.2210, "Neighbourhood park in Shenoy Nagar."),
    ("Panagal Park", "park", "t_nagar", 13.0410, 80.2347, "Well-known park in the T. Nagar shopping district."),
    ("Kellys Park", "park", "kilpauk", 13.0870, 80.2450, "Neighbourhood park near Kellys Corner."),
    ("Elliot's Beach Park", "park", "besant_nagar", 12.9994, 80.2696, "Beachfront park in Besant Nagar."),
    ("Marina Beach Open Space", "park", "triplicane", 13.0520, 80.2820, "Marina beachfront recreation area."),
    ("Adyar Poonga (Adyar Eco Park)", "park", "adyar", 13.0010, 80.2530, "Restored urban forest along the Adyar river."),
    ("Corporation Park, Velachery", "park", "velachery", 12.9800, 80.2200, "Neighbourhood park in Velachery."),
    ("Corporation Park, Ambattur", "park", "ambattur", 13.1130, 80.1530, "Neighbourhood park in Ambattur."),
    ("Chennai Corporation Park, Tambaram", "park", "tambaram", 12.9260, 80.0980, "Neighbourhood park in Tambaram."),
    ("Nandambakkam Park", "park", "nandambakkam", 12.9760, 80.1920, "Neighbourhood park near Ramapuram."),
    ("Thiruvanmiyur Beach Park", "park", "thiruvanmiyur", 12.9850, 80.2620, "Beachfront park in Thiruvanmiyur."),
    ("Chembarambakkam Lake Bund", "park", "chembarambakkam", 13.0060, 80.0600, "Reservoir bund; city drinking-water source."),

    # ------------------------------------------------------------------
    # EV CHARGING STATIONS  (indicative hub locations -- see module warning)
    # ------------------------------------------------------------------
    ("EV Fast Charging Hub, Phoenix MarketCity Velachery", "ev_station", "velachery", 12.9820, 80.2200,
     "Public charging hub at a large mall (approximate location; verify before use)."),
    ("EV Charging Point, Anna Nagar", "ev_station", "anna_nagar", 13.0890, 80.2130,
     "Public charging point (approximate location; verify before use)."),
    ("EV Charging Hub, Express Avenue Mall", "ev_station", "gopalapuram", 13.0540, 80.2650,
     "Public charging hub at a mall (approximate location; verify before use)."),
    ("EV Charging Hub, Chennai Airport", "ev_station", "meenambakkam", 12.9810, 80.1780,
     "Public charging hub near the airport (approximate location; verify before use)."),
    ("EV Charging Point, Porur IT Corridor", "ev_station", "porur", 13.0380, 80.1600,
     "Public charging point near an IT park (approximate location; verify before use)."),
    ("EV Charging Hub, Tidel Park", "ev_station", "thiruvanmiyur", 12.9830, 80.2480,
     "Public charging hub at an IT park (approximate location; verify before use)."),
    ("EV Charging Point, Guindy Industrial Estate", "ev_station", "guindy", 13.0070, 80.2260,
     "Public charging point in the industrial estate (approximate location; verify before use)."),
    ("EV Charging Hub, CMBT Koyambedu", "ev_station", "koyambedu", 13.0690, 80.1950,
     "Public charging hub at the bus terminus (approximate location; verify before use)."),

    # ------------------------------------------------------------------
    # PHARMACIES  (chain branches recorded at locality level)
    # ------------------------------------------------------------------
    ("Apollo Pharmacy, T. Nagar", "pharmacy", "t_nagar", 13.0430, 80.2340, "Retail pharmacy chain branch."),
    ("Apollo Pharmacy, Anna Nagar", "pharmacy", "anna_nagar", 13.0860, 80.2110, "Retail pharmacy chain branch."),
    ("Apollo Pharmacy, Adyar", "pharmacy", "adyar", 13.0030, 80.2560, "Retail pharmacy chain branch."),
    ("Apollo Pharmacy, Velachery", "pharmacy", "velachery", 12.9830, 80.2190, "Retail pharmacy chain branch."),
    ("Apollo Pharmacy, Tambaram", "pharmacy", "tambaram", 12.9260, 80.1020, "Retail pharmacy chain branch."),
    ("Apollo Pharmacy, Mylapore", "pharmacy", "mylapore", 13.0340, 80.2630, "Retail pharmacy chain branch."),
    ("Apollo Pharmacy, Kilpauk", "pharmacy", "kilpauk", 13.0850, 80.2410, "Retail pharmacy chain branch."),
    ("Apollo Pharmacy, Chromepet", "pharmacy", "chromepet", 12.9520, 80.1470, "Retail pharmacy chain branch."),
    ("MedPlus Pharmacy, Nungambakkam", "pharmacy", "nungambakkam", 13.0570, 80.2440, "Retail pharmacy chain branch."),
    ("MedPlus Pharmacy, Porur", "pharmacy", "porur", 13.0400, 80.1580, "Retail pharmacy chain branch."),
    ("Wellness Pharmacy, Besant Nagar", "pharmacy", "besant_nagar", 12.9990, 80.2680, "Retail pharmacy chain branch."),
    ("Neighbourhood Pharmacy, Ambattur", "pharmacy", "ambattur", 13.1130, 80.1550, "Independent retail pharmacy."),

    # ------------------------------------------------------------------
    # SUPERMARKETS / DEPARTMENT STORES
    # ------------------------------------------------------------------
    ("Saravana Stores, T. Nagar", "supermarket", "t_nagar", 13.0420, 80.2340, "Large department store."),
    ("Pothys, T. Nagar", "supermarket", "t_nagar", 13.0400, 80.2340, "Textile and department store."),
    ("Nalli Silks, T. Nagar", "supermarket", "t_nagar", 13.0410, 80.2350, "Textile and department store."),
    ("Spencer Plaza, Anna Salai", "supermarket", "teynampet", 13.0450, 80.2500, "Shopping mall with a supermarket."),
    ("Nilgiris, Adyar", "supermarket", "adyar", 13.0020, 80.2560, "Supermarket chain branch."),
    ("Nilgiris, Nungambakkam", "supermarket", "nungambakkam", 13.0577, 80.2445, "Supermarket chain branch."),
    ("Reliance Smart, Velachery", "supermarket", "velachery", 12.9840, 80.2190, "Supermarket chain branch."),
    ("More Supermarket, Anna Nagar", "supermarket", "anna_nagar", 13.0860, 80.2090, "Supermarket chain branch."),
    ("Heritage Fresh, Kilpauk", "supermarket", "kilpauk", 13.0840, 80.2410, "Supermarket chain branch."),
    ("Vishal Mega Mart, Purasawalkam", "supermarket", "purasawalkam", 13.0920, 80.2510, "Department store."),
    ("D-Mart, Ambattur", "supermarket", "ambattur", 13.1120, 80.1520, "Supermarket chain branch."),
    ("Grace Supermarket, Chromepet", "supermarket", "chromepet", 12.9500, 80.1450, "Neighbourhood supermarket."),
    ("Pazhamudir Nilayam, Mylapore", "supermarket", "mylapore", 13.0300, 80.2620, "Fruit and vegetable chain store."),
    ("Pazhamudir Nilayam, Anna Nagar", "supermarket", "anna_nagar", 13.0890, 80.2140, "Fruit and vegetable chain store."),

    # ------------------------------------------------------------------
    # RESTAURANTS
    # ------------------------------------------------------------------
    ("Murugan Idli Shop, T. Nagar", "restaurant", "t_nagar", 13.0437, 80.2345, "Well-known vegetarian restaurant."),
    ("Murugan Idli Shop, Adyar", "restaurant", "adyar", 13.0030, 80.2570, "Well-known vegetarian restaurant."),
    ("Ratna Cafe, Triplicane", "restaurant", "triplicane", 13.0520, 80.2740, "Long-standing filter-coffee and tiffin restaurant."),
    ("Hotel Saravana Bhavan, Mylapore", "restaurant", "mylapore", 13.0340, 80.2620, "Vegetarian restaurant chain."),
    ("Hotel Saravana Bhavan, Egmore", "restaurant", "egmore", 13.0740, 80.2610, "Vegetarian restaurant chain."),
    ("Anjappar Chettinad Restaurant, Anna Nagar", "restaurant", "anna_nagar", 13.0880, 80.2090, "Chettinad cuisine restaurant."),
    ("Anjappar Chettinad Restaurant, Velachery", "restaurant", "velachery", 12.9830, 80.2200, "Chettinad cuisine restaurant."),
    ("Adyar Ananda Bhavan (A2B), Adyar", "restaurant", "adyar", 13.0040, 80.2550, "Vegetarian restaurant chain."),
    ("Adyar Ananda Bhavan (A2B), Tambaram", "restaurant", "tambaram", 12.9250, 80.1020, "Vegetarian restaurant chain."),
    ("Mathsya Restaurant, Mylapore", "restaurant", "mylapore", 13.0310, 80.2610, "Vegetarian restaurant."),
    ("Annalakshmi Restaurant, Egmore", "restaurant", "egmore", 13.0750, 80.2600, "Vegetarian restaurant run by a trust."),
    ("Amethyst Cafe, Gopalapuram", "restaurant", "gopalapuram", 13.0470, 80.2580, "Cafe in a heritage bungalow."),
    ("Chamiers Cafe, Nandanam", "restaurant", "nandanam", 13.0280, 80.2410, "Cafe and bakery."),
    ("Peshawri, ITC Grand Chola, Guindy", "restaurant", "guindy", 13.0070, 80.2240, "Hotel restaurant."),
    ("Absolute Barbecue, Velachery", "restaurant", "velachery", 12.9850, 80.2200, "Barbecue restaurant chain."),
    ("Sangeetha Veg Restaurant, Royapettah", "restaurant", "gopalapuram", 13.0560, 80.2660, "Vegetarian restaurant chain."),

    # ------------------------------------------------------------------
    # PUBLIC UTILITIES / TRANSPORT INFRASTRUCTURE
    # ------------------------------------------------------------------
    ("Chennai Central Railway Station", "public_utility", "george_town", 13.0820, 80.2750,
     "Main railway terminus of southern India."),
    ("Egmore Railway Station", "public_utility", "egmore", 13.0739, 80.2614, "Major railway terminus."),
    ("Chennai International Airport", "public_utility", "meenambakkam", 12.9817, 80.1765,
     "International airport at Meenambakkam/Tirusulam."),
    ("Chennai Port Trust", "public_utility", "tondiarpet", 13.1050, 80.3000, "Major seaport."),
    ("Ripon Building (Greater Chennai Corporation HQ)", "public_utility", "chepauk", 13.0680, 80.2750,
     "Head office of the city corporation."),
    ("Connemara Public Library", "public_utility", "egmore", 13.0740, 80.2590, "State central library."),
    ("Anna Centenary Library", "public_utility", "kotturpuram", 13.0100, 80.2430, "Large public library."),
    ("General Post Office, Rajaji Salai", "public_utility", "george_town", 13.0880, 80.2780, "Head post office."),
    ("Madras High Court", "public_utility", "george_town", 13.0860, 80.2840, "State high court."),
    ("Central Metro Station", "public_utility", "george_town", 13.0810, 80.2760, "Chennai Metro rail station."),
    ("Egmore Metro Station", "public_utility", "egmore", 13.0730, 80.2620, "Chennai Metro rail station."),
    ("Alandur Metro Station", "public_utility", "alandur", 12.9950, 80.2030, "Chennai Metro interchange station."),
    ("Airport Metro Station", "public_utility", "meenambakkam", 12.9800, 80.1740, "Chennai Metro rail station."),
    ("Little Mount Metro Station", "public_utility", "saidapet", 13.0200, 80.2250, "Chennai Metro rail station."),
    ("Guindy Metro Station", "public_utility", "guindy", 13.0070, 80.2210, "Chennai Metro rail station."),
    ("CMBT Metro Station", "public_utility", "koyambedu", 13.0700, 80.1950, "Chennai Metro rail station."),
    ("TANGEDCO Headquarters, Anna Salai", "public_utility", "teynampet", 13.0440, 80.2490,
     "State electricity utility head office."),
    ("Greater Chennai Corporation Zonal Office, Adyar", "public_utility", "adyar", 13.0000, 80.2560,
     "City corporation zonal office."),
]


def curated_category_prefixes() -> dict[str, str]:
    """Short id prefixes per category, used to build readable POI ids."""
    return {
        "hospital": "HOS",
        "school": "SCH",
        "police_station": "POL",
        "bus_stop": "BUS",
        "park": "PRK",
        "ev_station": "EV",
        "pharmacy": "PHA",
        "supermarket": "SUP",
        "restaurant": "RES",
        "public_utility": "UTL",
    }


def locality_name(key: str) -> Optional[str]:
    locality = LOCALITIES.get(key)
    return locality.name if locality else None
