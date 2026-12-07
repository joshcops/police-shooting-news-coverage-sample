"""
DMA resolver: city/county/state -> Nielsen TV media market (DMA).

Written for the earlier Washington Post pipeline and reused unchanged by
02_assign_media_markets.py, which imports its lookup and override tables and
its resolve functions. Running this file directly reproduces the old WaPo
market tagging; the GVA pipeline does not need that step.
"""
import pandas as pd
import os
import re
import requests
import unicodedata
from collections import Counter

import config as _config

# --- CONFIGURATION ---
INPUT_CSV = str(_config.WAPO_CSV)
OUTPUT_CSV = str(_config.INTERIM / 'wapo_with_markets.csv')

# Primary city DB (kelvins) — has lat/lng, ~30k cities
CITY_DB_URL = "https://raw.githubusercontent.com/kelvins/US-Cities-Database/main/csv/us_cities.csv"
CITY_DB_FILE = str(_config.CITY_DB_FILE)

# Secondary city DB (grammakov) — broader coverage including aliases, ~63k rows
CITY_DB2_URL = "https://raw.githubusercontent.com/grammakov/USA-cities-and-states/master/us_cities_states_counties.csv"
CITY_DB2_FILE = str(_config.CITY_DB2_FILE)

# Tertiary city DB (scpike) — ZIP-derived, covers most CDPs and incorporated suburbs
CITY_DB3_URL = "https://raw.githubusercontent.com/scpike/us-state-county-zip/master/geo-data.csv"
CITY_DB3_FILE = str(_config.CITY_DB3_FILE)

# County → DMA (alex-patton)
TVDMA_URL = "https://raw.githubusercontent.com/alex-patton/US-TVDMA-BY-COUNTY/master/usa-tvdma-county.csv"
TVDMA_FILE = str(_config.TVDMA_FILE)

# Output DMA names (preserved from existing pipeline)
DMA_LIST = [
    "ABILENE-SWEETWATER", "ALBANY, GA", "ALBANY-SCHENECTADY-TROY", "ALBUQUERQUE-SANTA FE", "ALEXANDRIA, LA",
    "ALPENA", "AMARILLO", "ANCHORAGE", "ATLANTA", "AUGUSTA", "AUSTIN", "BAKERSFIELD", "BALTIMORE", "BANGOR",
    "BATON ROUGE", "BEAUMONT-PORT ARTHUR", "BEND, OR", "BILLINGS-HARDIN", "BILOXI-GULFPORT-PASCAGOULA",
    "BINGHAMTON", "BIRMINGHAM", "BLUEFIELD-BECKLEY-OAK HILL", "BOISE", "BOSTON", "BOWLING GREEN", "BUFFALO",
    "BURLINGTON-PLATTSBURGH", "BUTTE-BOZEMAN", "CASPER-RIVERTON", "CEDAR RAPIDS-WATERLOO-DUBUQUE",
    "CHAMPAIGN-SPRINGFIELD-DECATUR", "CHARLESTON, SC", "CHARLESTON-HUNTINGTON", "CHARLOTTE",
    "CHARLOTTESVILLE", "CHATTANOOGA", "CHEYENNE-SCOTTSBLUFF-DURANGO", "CHICAGO", "CHICO-REDDING",
    "CINCINNATI", "CLARKSBURG-WESTON", "CLEVELAND", "COLORADO SPRINGS-PUEBLO", "COLUMBIA, SC",
    "COLUMBIA-JEFFERSON CITY", "COLUMBUS, GA", "COLUMBUS, OH", "COLUMBUS-TUPELO", "CORPUS CHRISTI",
    "DALLAS-FT. WORTH", "DAVENPORT-ROCK ISLE-MOLINE-QUAD CITY", "DAYTON", "DENVER", "DES MOINES", "DETROIT",
    "DOTHAN", "DULUTH-SUPERIOR", "EL PASO", "ELMIRA", "ERIE", "EUGENE", "EUREKA", "EVANSVILLE", "FAIRBANKS",
    "FARGO-MOORHEAD", "FLINT-SAGINAW-BAY CITY", "FT. MYERS-NAPLES", "FT. SMITH-FAYETTEVILLE", "FT. WAYNE",
    "FRESNO-VISALIA", "GAINESVILLE", "GRAND JUNCTION-MONTROSE", "GRAND RAPIDS-KALAMAZOO-BATTLE CREEK",
    "GREAT FALLS", "GREEN BAY-APPLETON", "GREENSBORO-HIGH POINT-WINSTON SALEM",
    "GREENVILLE-NEW BERN-WASHINGTON", "GREENVILLE-SPARTANBURG-ASHEVILLE", "GREENWOOD-GREENVILLE",
    "HARLINGEN-WESLACO-BROWNSVILLE-MCALLEN", "HARRISBURG-LANCASTER-LEBANON-YORK", "HARRISONBURG",
    "HARTFORD-NEW HAVEN", "HATTIESBURG-LAUREL", "HELENA", "HONOLULU", "HOUSTON",
    "HUNTSVILLE-DECATUR-FLORENCE", "IDAHO FALLS-POCATELLO", "INDIANAPOLIS", "JACKSON, MS", "JACKSON, TN",
    "JACKSONVILLE", "JOHNSTOWN-ALTOONA", "JONESBORO", "JOPLIN-PITTSBURG", "JUNEAU", "KANSAS CITY",
    "KNOXVILLE", "LA CROSSE-EAU CLAIRE", "LAFAYETTE, IN", "LAFAYETTE, LA", "LAKE CHARLES", "LANSING",
    "LAREDO", "LAS VEGAS", "LEXINGTON", "LIMA", "LINCOLN-HASTINGS-KEARNEY", "LITTLE ROCK-PINE BLUFF",
    "LOS ANGELES", "LOUISVILLE", "LUBBOCK", "MACON", "MADISON", "MANKATO", "MARQUETTE",
    "MCALLEN-BROWNSVILLE", "MEDFORD-KLAMATH FALLS", "MEMPHIS", "MERIDIAN", "MIAMI", "MILWAUKEE",
    "MINNEAPOLIS-ST. PAUL", "MINOT-BISMARK-DICKINSON-GLENDIVE", "MISSOULA", "MOBILE-PENSACOLA",
    "MONROE-EL DORADO", "MONTEREY-SALINAS", "MONTGOMERY-SELMA", "NASHVILLE", "NATIONAL", "NEW ENGLAND",
    "NEW ORLEANS", "NEW YORK", "NORFOLK-PORTSMOUTH-NEWPORT NEWS-HAMPTON", "NORTH PLATTE", "ODESSA-MIDLAND",
    "OKLAHOMA CITY", "OMAHA", "ORLANDO-DAYTONA BEACH-MELBOURNE", "OTTUMWA-KIRKSVILLE",
    "PADUCAH-C.GIRD-HARBG-MT VN", "PALM SPRINGS", "PANAMA CITY", "PARKERSBURG", "PEORIA-BLOOMINGTON",
    "PHILADELPHIA", "PHOENIX", "PITTSBURGH", "PORTLAND, OR", "PORTLAND-AUBURN", "PRESQUE ISLE",
    "PROVIDENCE-NEW BEDFORD", "QUINCY-HANNIBAL", "RALEIGH-DURHAM", "RAPID CITY", "RENO", "RICHMOND",
    "ROANOKE-LYNCHBURG", "ROCHESTER, NY", "ROCHESTER-MASON CITY-AUSTIN", "ROCKFORD", "SACRAMENTO-STOCKTON",
    "SALISBURY", "SALT LAKE CITY", "SAN ANGELO", "SAN ANTONIO", "SAN DIEGO",
    "SAN FRANCISCO-OAKLAND-SAN JOSE", "SANTA BARBARA-SANTA MARIA-SAN LUIS OBISPO", "SAVANNAH",
    "SEATTLE-TACOMA", "SHERMAN-DENISON TX and ADA-ARDMORE OK", "SHERMAN-DENISON TX/ADA-ARDMORE OK",
    "SHREVEPORT-TEXARKANA", "SIOUX CITY", "SIOUX FALLS", "SOUTH BEND-ELKHART", "SPOKANE",
    "SPRINGFIELD, MO", "SPRINGFIELD-HOLYOKE", "ST. JOSEPH", "ST. LOUIS", "SYRACUSE", "TALLAHASSEE",
    "TAMPA-ST. PETERSBURG", "TERRE HAUTE", "TOLEDO", "TOPEKA", "TRAVERSE CITY-CADILLAC",
    "TRI-CITIES, TN-VA", "TUCSON", "TULSA", "TWIN FALLS", "TYLER-LONGVIEW", "UTICA", "VICTORIA",
    "WACO-TEMPLE-BRYAN", "WASHINGTON, DC", "WATERTOWN-CARTHAGE", "WAUSAU-RHEINLANDER",
    "WEST PALM BEACH-FT PIERCE-VERO BEACH", "WHEELING-STEUBENVILLE", "WICHITA FALLS-LAWTON",
    "WICHITA-HUTCHINSON", "WILKES BARRE-SCRANTON", "WILMINGTON", "YAKIMA", "YOUNGSTOWN",
    "YUMA-EL CENTRO", "ZANESVILLE"
]

# Manual overrides for ambiguous DMA-name translation (alex-patton → DMA_LIST entry)
MANUAL_DMA_OVERRIDES = {
    "Glendive, MT DMA": "MINOT-BISMARK-DICKINSON-GLENDIVE",
    "Springfield - Holyoke, MA DMA": "SPRINGFIELD-HOLYOKE",
    "Sherman - Ada, OK - TX DMA": "SHERMAN-DENISON TX and ADA-ARDMORE OK",
    "Harlingen - Weslaco - Brownsville - McAllen, TX DMA": "HARLINGEN-WESLACO-BROWNSVILLE-MCALLEN",
}

# alex-patton has no DC entries — DC counties resolve to "WASHINGTON, DC" directly.
# alex-patton omits a few counties created/renamed after their snapshot; map them by hand.
COUNTY_DIRECT_DMA = {
    ("DC", "DISTRICT OF COLUMBIA"): "WASHINGTON, DC",
    ("CO", "BROOMFIELD"): "DENVER",          # carved out of Adams/Boulder/Jefferson/Weld in 2001
    ("AK", "KUSILVAK"): None,                # renamed 2015 from Wade Hampton — Unmeasured
    ("ND", "WILLIAMS"): "MINOT-BISMARK-DICKINSON-GLENDIVE",
    ("SD", "OGLALA LAKOTA"): "RAPID CITY",   # renamed 2015 from Shannon
}

# NYC boroughs: city name → (state, county) for direct lookup
NYC_BOROUGHS = {
    "MANHATTAN": ("NY", "NEW YORK"),
    "BROOKLYN": ("NY", "KINGS"),
    "QUEENS": ("NY", "QUEENS"),
    "BRONX": ("NY", "BRONX"),
    "STATEN ISLAND": ("NY", "RICHMOND"),
}

# Exact incident overrides for edge cases we want to reproduce deterministically.
# Key format: (date string from input CSV, victim name) -> DMA_LIST entry.
INCIDENT_DMA_OVERRIDES = {
    ("2020-03-18", "Steven Alire"): "GRAND JUNCTION-MONTROSE",
    ("2020-11-17", "Shawn Braddy"): "BALTIMORE",
    ("2016-12-31", "Chase Anthony Tuseth"): "MANKATO",
    ("2017-03-30", "Christopher Angelo Pizzichetta"): "NEW YORK",
    ("2018-05-11", "Bradley Daniel Webster"): "TULSA",
}

# Direct (state, city) → user DMA overrides for cities absent from all 3 reference datasets
# (typically post-2010 incorporations, neighborhoods, CDPs, common typos, reservations).
# Format: (state, _token(city)) → DMA_LIST entry. Add entries here as needed.
CITY_OVERRIDES = {
    # --- Hawaii (entire state is HONOLULU DMA) ---
    ("HI", "PUNA"): "HONOLULU",
    ("HI", "KALIHI"): "HONOLULU",
    ("HI", "KAKAAKO"): "HONOLULU",
    ("HI", "NANAKULI"): "HONOLULU",
    ("HI", "NORTH SHORE"): "HONOLULU",
    ("HI", "MAKAHA"): "HONOLULU",
    ("HI", "WAIKIKI"): "HONOLULU",
    ("HI", "MOLOKAI"): "HONOLULU",

    # --- Common typos ---
    ("IL", "JOILET"): "CHICAGO",                     # Joliet
    ("AZ", "TUSCSON"): "TUCSON",
    ("AZ", "TUSCON"): "TUCSON",
    ("TN", "MUFREESBORO"): "NASHVILLE",              # Murfreesboro
    ("TX", "BRACKETVILLE"): "SAN ANTONIO",           # Brackettville
    ("FL", "BOYTON BEACH"): "WEST PALM BEACH-FT PIERCE-VERO BEACH",
    ("CA", "CITRUS HEIGHS"): "SACRAMENTO-STOCKTON",
    ("FL", "CAROLLWOOD"): "TAMPA-ST. PETERSBURG",
    ("CA", "WATSONSVILLE"): "SAN FRANCISCO-OAKLAND-SAN JOSE",  # Watsonville
    ("TX", "WATAGUA"): "DALLAS-FT. WORTH",           # Watauga
    ("IN", "COLUMBUA"): "INDIANAPOLIS",              # Columbus IN
    ("TX", "GRAND PRARIE"): "DALLAS-FT. WORTH",
    ("LA", "LAKES CHARLES"): "LAKE CHARLES",
    ("UT", "MILCREEK"): "SALT LAKE CITY",
    ("PA", "PHILADEPHIA"): "PHILADELPHIA",
    ("CO", "RANGLEY"): "GRAND JUNCTION-MONTROSE",    # Rangely
    ("MS", "PELEHATCHIE"): "JACKSON, MS",            # Pelahatchie
    ("NM", "RUDIOSO"): "ALBUQUERQUE-SANTA FE",       # Ruidoso
    ("TN", "ELIZABETHON"): "TRI-CITIES, TN-VA",      # Elizabethton
    ("TN", "CLARKVILLE"): "NASHVILLE",               # Clarksville
    ("FL", "JACKSONSVILLE"): "JACKSONVILLE",
    ("KY", "SIMPSONSVILLE"): "LOUISVILLE",           # Simpsonville
    ("CA", "MCKINNEYVILLE"): "EUREKA",               # McKinleyville
    ("FL", "WEEKI WACHI"): "TAMPA-ST. PETERSBURG",   # Weeki Wachee
    ("FL", "LAKES WALES"): "ORLANDO-DAYTONA BEACH-MELBOURNE",  # Lake Wales
    ("MO", "POPULAR BLUFF"): "PADUCAH-C.GIRD-HARBG-MT VN",     # Poplar Bluff
    ("WI", "FON DU LOC"): "MILWAUKEE",               # Fond du Lac
    ("WA", "PUYALLAP"): "SEATTLE-TACOMA",            # Puyallup
    ("OH", "NORTH OLMSTEAD"): "CLEVELAND",           # North Olmsted
    ("PA", "NORTH HUNTINGTON"): "PITTSBURGH",        # North Huntingdon
    ("AL", "KILLEEN"): "HUNTSVILLE-DECATUR-FLORENCE",# Killen
    ("TX", "WESLASCO"): "HARLINGEN-WESLACO-BROWNSVILLE-MCALLEN",
    ("TX", "LACY LAKEVIEW"): "WACO-TEMPLE-BRYAN",
    ("VA", "NORMAN"): "RICHMOND",                    # likely Norman, VA — Greene County
    ("AL", "BROOKSVILLE"): "BIRMINGHAM",             # Blount County
    ("AL", "BARNWELL"): "MOBILE-PENSACOLA",          # AL town in Baldwin County
    ("TN", "LAKELAND"): "MEMPHIS",                   # Shelby County

    # --- NYC area ---
    ("NY", "CONEY ISLAND"): "NEW YORK",
    ("NY", "EAST FLATBUSH"): "NEW YORK",
    ("NY", "TREMONT"): "NEW YORK",                   # Bronx
    ("NY", "LONG ISLAND"): "NEW YORK",
    ("NY", "ROOSEVELT ISLAND"): "NEW YORK",
    ("NY", "RAMAPO"): "NEW YORK",                    # Rockland
    ("NY", "PEMBROKE"): "BUFFALO",                   # Genesee
    ("NY", "LEE"): "UTICA",                          # Oneida
    ("NY", "GLENVILLE"): "ALBANY-SCHENECTADY-TROY",  # Schenectady
    ("NY", "GATES"): "ROCHESTER, NY",                # Monroe
    ("NY", "ARIETTA"): "ALBANY-SCHENECTADY-TROY",    # Hamilton

    # --- LA area neighborhoods/CDPs ---
    ("CA", "JURUPA VALLEY"): "LOS ANGELES",          # Riverside (LA DMA)
    ("CA", "HOLLYWOOD"): "LOS ANGELES",
    ("CA", "HOLLYWOOD HILLS"): "LOS ANGELES",
    ("CA", "EAST HOLLYWOOD"): "LOS ANGELES",
    ("CA", "FLORENCE"): "LOS ANGELES",
    ("CA", "EL SERENO"): "LOS ANGELES",
    ("CA", "BOYLE HEIGHTS"): "LOS ANGELES",
    ("CA", "BALDWIN HILLS"): "LOS ANGELES",
    ("CA", "VALINDA"): "LOS ANGELES",
    ("CA", "CITY TERRACE"): "LOS ANGELES",
    ("CA", "COMMERCE"): "LOS ANGELES",
    ("CA", "HIGHGROVE"): "LOS ANGELES",              # Riverside
    ("CA", "PINION HILLS"): "LOS ANGELES",           # San Bernardino
    ("CA", "BIG BEAR"): "LOS ANGELES",               # San Bernardino
    ("CA", "CHARLESTON VIEW"): "LOS ANGELES",        # Inyo
    ("CA", "ASHLAND"): "SAN FRANCISCO-OAKLAND-SAN JOSE",  # Alameda
    ("CA", "CORDELIA"): "SAN FRANCISCO-OAKLAND-SAN JOSE", # Solano
    ("CA", "SANTA NELLA"): "FRESNO-VISALIA",         # Merced
    ("CA", "WOODVILLE"): "FRESNO-VISALIA",           # Tulare
    ("CA", "LINDA"): "SACRAMENTO-STOCKTON",          # Yuba
    ("CA", "NATOMAS"): "SACRAMENTO-STOCKTON",        # Sacramento
    ("CA", "ALTA SIERRA"): "SACRAMENTO-STOCKTON",    # Nevada
    ("CA", "OILDALE"): "BAKERSFIELD",                # Kern
    ("CA", "ONO"): "CHICO-REDDING",                  # Shasta
    ("CA", "O BRIEN"): "CHICO-REDDING",              # Shasta (apostrophe stripped by _token)
    ("CA", "HAPPY VALLEY"): "CHICO-REDDING",         # Shasta
    ("CA", "HOME GARDEN"): "FRESNO-VISALIA",         # Kings
    ("CA", "HOPE RANCH"): "SANTA BARBARA-SANTA MARIA-SAN LUIS OBISPO",
    ("CA", "PACIFIC BEACH"): "SAN DIEGO",
    ("CA", "POINT LOMA"): "SAN DIEGO",
    ("CA", "UNIVERSITY CITY"): "SAN DIEGO",
    ("CA", "BARONA INDIAN RESERVATION"): "SAN DIEGO",
    ("CA", "WEITCHPEC"): "EUREKA",                   # Humboldt
    ("CA", "VALLEY VIEW"): "LOS ANGELES",            # San Bernardino
    ("CA", "POINT RICHMOND"): "SAN FRANCISCO-OAKLAND-SAN JOSE",  # Contra Costa

    # --- Texas ---
    ("TX", "OAK CLIFF"): "DALLAS-FT. WORTH",
    ("TX", "CINCO RANCH"): "HOUSTON",
    ("TX", "GREENSPOINT"): "HOUSTON",
    ("TX", "CLOVERLEAF"): "HOUSTON",
    ("TX", "FOREST HILL"): "DALLAS-FT. WORTH",
    ("TX", "FLOUR BLUFF"): "CORPUS CHRISTI",
    ("TX", "CEDAR LAKE"): "HOUSTON",
    ("TX", "GLENN HEIGHTS"): "DALLAS-FT. WORTH",
    ("TX", "VINTON"): "EL PASO",
    ("TX", "LANTANA"): "DALLAS-FT. WORTH",
    ("TX", "COVE"): "WACO-TEMPLE-BRYAN",
    ("TX", "MCCAMEY"): "ODESSA-MIDLAND",
    ("TX", "OAK RIDGE NORTH"): "HOUSTON",
    ("TX", "FUQUA"): "HOUSTON",
    ("TX", "CHAPENO"): "HARLINGEN-WESLACO-BROWNSVILLE-MCALLEN",
    ("TX", "EL CENTRO"): "EL PASO",                  # tiny CDP near El Paso (data artifact)
    ("TX", "CLEAR LAKE SHORES"): "HOUSTON",
    ("TX", "SOCORRO"): "EL PASO",
    ("TX", "GHOLSON"): "WACO-TEMPLE-BRYAN",
    ("TX", "GLEN VALLEY"): "DALLAS-FT. WORTH",
    ("TX", "WEST ODESSA"): "ODESSA-MIDLAND",

    # --- Florida ---
    ("FL", "SPRINGFIELD"): "PANAMA CITY",            # Bay
    ("FL", "VIERA"): "ORLANDO-DAYTONA BEACH-MELBOURNE",
    ("FL", "NORTH LAUDERDALE"): "MIAMI",
    ("FL", "LEALMAN"): "TAMPA-ST. PETERSBURG",
    ("FL", "KENDALE LAKES"): "MIAMI",
    ("FL", "GRANT VALKARIA"): "ORLANDO-DAYTONA BEACH-MELBOURNE",
    ("FL", "HOG VALLEY"): "ORLANDO-DAYTONA BEACH-MELBOURNE",
    ("FL", "STOCK ISLAND"): "MIAMI",                 # Monroe
    ("FL", "LAKE ASBURY"): "JACKSONVILLE",           # Clay
    ("FL", "MANDARIN"): "JACKSONVILLE",              # Duval
    ("FL", "PERDIDO KEY"): "MOBILE-PENSACOLA",
    ("FL", "NORTH ESCAMBIA"): "MOBILE-PENSACOLA",
    ("FL", "WARRINGTON"): "MOBILE-PENSACOLA",
    ("FL", "OKALOOSA ISLAND"): "MOBILE-PENSACOLA",
    ("FL", "SAN CARLOS PARK"): "FT. MYERS-NAPLES",
    ("FL", "LAUDERDALE LAKES"): "MIAMI",
    ("FL", "SILVER SPRINGS SHORES"): "ORLANDO-DAYTONA BEACH-MELBOURNE",
    ("FL", "WILLISTON HIGHLANDS"): "GAINESVILLE",
    ("FL", "TOWN N COUNTRY"): "TAMPA-ST. PETERSBURG",
    ("FL", "BRUCE"): "MOBILE-PENSACOLA",
    ("FL", "GIFFORD"): "WEST PALM BEACH-FT PIERCE-VERO BEACH",
    ("FL", "WESTON"): "MIAMI",
    ("FL", "TEMPLE TERRACE"): "TAMPA-ST. PETERSBURG",
    ("FL", "LITTLE HAVANA"): "MIAMI",
    ("FL", "DORAL"): "MIAMI",
    ("FL", "HALLANDALE BEACH"): "MIAMI",
    ("FL", "LAUDERHILL"): "MIAMI",
    ("GA", "LAKE LANIER"): "ATLANTA",                # Hall County GA

    # --- Utah ---
    ("UT", "CLINTON"): "SALT LAKE CITY",             # Davis
    ("UT", "MILLCREEK"): "SALT LAKE CITY",
    ("UT", "BLUFFDALE"): "SALT LAKE CITY",
    ("UT", "TAYLORSVILLE"): "SALT LAKE CITY",
    ("UT", "SUGAR HOUSE"): "SALT LAKE CITY",
    ("UT", "WEST HAVEN"): "SALT LAKE CITY",
    ("UT", "WEST HAVEN CITY"): "SALT LAKE CITY",
    ("UT", "WEST POINT"): "SALT LAKE CITY",
    ("UT", "RIVERDALE"): "SALT LAKE CITY",
    ("UT", "ARAGONITE"): "SALT LAKE CITY",
    ("UT", "LOGAN CANYON"): "SALT LAKE CITY",
    ("UT", "BALLARD"): "SALT LAKE CITY",

    # --- Colorado ---
    ("CO", "CENTENNIAL"): "DENVER",
    ("CO", "WESTMINISTER"): "DENVER",                # typo
    ("CO", "FRIENDLY HILLS"): "DENVER",              # Jefferson CDP
    ("CO", "VALDEZ"): "ALBUQUERQUE-SANTA FE",        # Las Animas
    ("CO", "HANOVER"): "COLORADO SPRINGS-PUEBLO",    # El Paso
    ("CO", "BRANDON"): "COLORADO SPRINGS-PUEBLO",    # Kiowa (eastern CO; Pueblo DMA per Nielsen)
    ("CO", "ORCHARD MESA"): "GRAND JUNCTION-MONTROSE",
    ("CO", "LASALLE"): "DENVER",                     # Weld
    ("CO", "CLEAR CREEK CANYON"): "DENVER",          # Jefferson
    ("CO", "SUMMIT COVE"): "DENVER",                 # Summit

    # --- Georgia ---
    ("GA", "BROOKHAVEN"): "ATLANTA",
    ("GA", "JOHNS CREEK"): "ATLANTA",
    ("GA", "SUGAR HILL"): "ATLANTA",
    ("GA", "FLEMINGTON"): "SAVANNAH",
    ("GA", "SALACOA"): "ATLANTA",                    # Cherokee
    ("GA", "WOODVILLE"): "ATLANTA",                  # Greene
    ("GA", "ROCKVILLE"): "AUGUSTA",                  # Glascock
    ("GA", "MT AIRY"): "ATLANTA",                    # Habersham (per Nielsen)
    ("GA", "MOUNT AIRY"): "ATLANTA",                 # Habersham (per Nielsen)

    # --- Wisconsin ---
    ("WI", "GENEVA"): "MILWAUKEE",                   # Walworth (Milwaukee DMA per Nielsen)
    ("WI", "WESTON"): "WAUSAU-RHEINLANDER",          # Marathon
    ("WI", "GRAND RAPIDS"): "WAUSAU-RHEINLANDER",    # Wood
    ("WI", "PARIS"): "MILWAUKEE",                    # Kenosha (Milwaukee DMA per Nielsen)
    ("WI", "LAKE HALLIE"): "LA CROSSE-EAU CLAIRE",   # Chippewa (Eau Claire DMA)
    ("WI", "LEON"): "LA CROSSE-EAU CLAIRE",          # Monroe
    ("WI", "MORSE"): "DULUTH-SUPERIOR",              # Ashland
    ("WI", "TOWN OF LAFAYETTE"): "MILWAUKEE",        # Walworth (Milwaukee DMA per Nielsen)
    ("WI", "STRONGS PRAIRIE"): "WAUSAU-RHEINLANDER", # Adams (northern; Wausau DMA)
    ("WI", "PADDOCK LAKE"): "MILWAUKEE",             # Kenosha (Milwaukee DMA per Nielsen)
    ("WI", "RIB MOUNTAIN"): "WAUSAU-RHEINLANDER",
    ("WI", "CORNING"): "WAUSAU-RHEINLANDER",         # Lincoln
    ("WI", "GRAND CHUTE"): "GREEN BAY-APPLETON",
    ("WI", "FOX CROSSING"): "GREEN BAY-APPLETON",
    ("WI", "WAUWATOSA"): "MILWAUKEE",
    ("WI", "GOETZ"): "WAUSAU-RHEINLANDER",           # Marathon (best guess)
    ("WI", "YORK"): "MADISON",                       # multiple Yorks; Dane is Madison DMA

    # --- Pennsylvania ---
    ("PA", "FOREST HILLS"): "PITTSBURGH",
    ("PA", "LOWER BURRELL"): "PITTSBURGH",
    ("PA", "GERMANTOWN"): "PHILADELPHIA",
    ("PA", "HERRICK TOWNSHIP"): "WILKES BARRE-SCRANTON",  # Susquehanna
    ("PA", "STRABAN TOWNSHIP"): "HARRISBURG-LANCASTER-LEBANON-YORK",  # Adams
    ("PA", "FORKS TOWNSHIP"): "PHILADELPHIA",        # Northampton
    ("PA", "SALTLICK TOWNSHIP"): "PITTSBURGH",       # Fayette
    ("PA", "LOWER MOUNT BETHEL"): "PHILADELPHIA",    # Northampton
    ("PA", "LOWER MACUNGIE TOWNSHIP"): "PHILADELPHIA",   # Lehigh
    ("PA", "POCONO TOWNSHIP"): "WILKES BARRE-SCRANTON",  # Monroe
    ("PA", "PLAINS TOWNSHIP"): "WILKES BARRE-SCRANTON",  # Luzerne
    ("PA", "SHALER TOWNSHIP"): "PITTSBURGH",         # Allegheny
    ("PA", "WILLIAMS TOWNSHIP"): "PHILADELPHIA",     # Northampton
    ("PA", "HAZLE TOWNSHIP"): "WILKES BARRE-SCRANTON",   # Luzerne
    ("PA", "SPRING GARDEN TOWNSHIP"): "HARRISBURG-LANCASTER-LEBANON-YORK",  # York
    ("PA", "REED TOWNSHIP"): "HARRISBURG-LANCASTER-LEBANON-YORK",  # Dauphin
    ("PA", "MEAD TOWNSHIP"): "ERIE",                 # Crawford
    ("PA", "MUHLENBERG TOWNSHIP"): "PHILADELPHIA",   # Berks

    # --- Arizona ---
    ("AZ", "GUADALUPE"): "PHOENIX",
    ("AZ", "AHWATUKEE"): "PHOENIX",
    ("AZ", "GILA RIVER"): "PHOENIX",
    ("AZ", "TOHONO O ODHAM NATION RESERVATION"): "TUCSON",
    ("AZ", "SALT RIVER RESERVATION"): "PHOENIX",
    ("AZ", "PICTURE ROCKS"): "TUCSON",
    ("AZ", "THREE POINTS"): "TUCSON",
    ("AZ", "WILCOX"): "TUCSON",                      # Willcox in Cochise
    ("AZ", "LAKE HAVASU"): "LAS VEGAS",              # Mohave
    ("AZ", "BEAVER DAM"): "LAS VEGAS",               # Mohave
    ("AZ", "WILHOIT"): "PHOENIX",                    # Yavapai
    ("AZ", "PINETOP LAKESIDE"): "PHOENIX",           # Navajo (southern White Mountains; PHOENIX DMA per Nielsen)
    ("AZ", "GOLDEN SHORES"): "LAS VEGAS",            # Mohave
    ("AZ", "GRAND CANYON CAVERNS"): "PHOENIX",       # Coconino
    ("AZ", "VILLAGE OF OAK CREEK"): "PHOENIX",       # Yavapai
    ("AZ", "FORT APACHE RESERVATION"): "ALBUQUERQUE-SANTA FE",

    # --- Alaska ---
    ("AK", "SPENARD"): "ANCHORAGE",
    ("AK", "BARROW"): "ANCHORAGE",
    ("AK", "PILOT STATION"): "ANCHORAGE",            # Kusilvak (unmeasured) — default to Anchorage
    ("AK", "HOLY CROSS"): "FAIRBANKS",               # Yukon-Koyukuk
    ("AK", "SELAWIK"): "FAIRBANKS",                  # Northwest Arctic
    ("AK", "ANIAK"): "ANCHORAGE",                    # Bethel
    ("AK", "COPPER CENTER"): "ANCHORAGE",
    ("AK", "CHEFORNAK"): "ANCHORAGE",                # Bethel
    ("AK", "POINT HOPE"): "ANCHORAGE",               # North Slope

    # --- New Jersey ---
    ("NJ", "MANCHESTER"): "NEW YORK",                # Ocean (NY DMA per Nielsen)
    ("NJ", "MANCHESTER TOWNSHIP"): "NEW YORK",
    ("NJ", "VENTNOR"): "PHILADELPHIA",               # Atlantic
    ("NJ", "HARDWICK"): "NEW YORK",                  # Warren
    ("NJ", "BYRAM"): "NEW YORK",                     # Sussex
    ("NJ", "BUENA VISTA"): "PHILADELPHIA",           # Atlantic
    ("NJ", "MAURICE RIVER"): "PHILADELPHIA",         # Cumberland
    ("NJ", "KNOWLTON TOWNSHIP"): "NEW YORK",         # Warren
    ("NJ", "LOGAN TOWNSHIP"): "PHILADELPHIA",        # Gloucester
    ("NJ", "BASS RIVER"): "PHILADELPHIA",            # Burlington
    ("NJ", "LITTLE EGG HARBOR"): "NEW YORK",         # Ocean (NY DMA per Nielsen)
    ("NJ", "LITTLE EGG HARBOR TOWNSHIP"): "NEW YORK",
    ("NJ", "IDEAL BEACH"): "NEW YORK",               # Monmouth
    ("NJ", "HADDON TOWNSHIP"): "PHILADELPHIA",       # Camden

    # --- Tennessee ---
    ("TN", "WHITEHAVEN"): "MEMPHIS",
    ("TN", "RALEIGH"): "MEMPHIS",
    ("TN", "LAFOLLETTE"): "KNOXVILLE",
    ("TN", "MCLEMORESVILLE"): "JACKSON, TN",
    ("TN", "MT JULIET"): "NASHVILLE",
    ("TN", "MOUNT JULIET"): "NASHVILLE",
    ("TN", "MT PLEASANT"): "NASHVILLE",
    ("TN", "MOUNT PLEASANT"): "NASHVILLE",
    ("TN", "MCDONALD"): "CHATTANOOGA",
    ("TN", "WALTER HILL"): "NASHVILLE",              # Rutherford
    ("TN", "FARRAGUT"): "KNOXVILLE",                 # Knox
    ("TN", "NEW CENTER"): "NASHVILLE",               # best guess
    ("TN", "WALNUT GROVE"): "NASHVILLE",             # Sumner

    # --- Kentucky ---
    ("KY", "ELSMERE"): "CINCINNATI",                 # Kenton
    ("KY", "VILLA HILLS"): "CINCINNATI",
    ("KY", "PLANO"): "NASHVILLE",                    # Christian
    ("KY", "TAYLOR MILL"): "CINCINNATI",
    ("KY", "MONTGOMERY CREEK"): "LEXINGTON",         # Perry
    ("KY", "BRADFORDTOWN"): "LEXINGTON",
    ("KY", "TEETERSVILLE"): "LEXINGTON",

    # --- Minnesota ---
    ("MN", "NEW HOPE"): "MINNEAPOLIS-ST. PAUL",
    ("MN", "FALCON HEIGHTS"): "MINNEAPOLIS-ST. PAUL",
    ("MN", "MOUNDS VIEW"): "MINNEAPOLIS-ST. PAUL",
    ("MN", "OTSEGO"): "MINNEAPOLIS-ST. PAUL",
    ("MN", "VINELAND"): "MINNEAPOLIS-ST. PAUL",      # Mille Lacs

    # --- North Carolina ---
    ("NC", "MT AIRY"): "GREENSBORO-HIGH POINT-WINSTON SALEM",
    ("NC", "MOUNT AIRY"): "GREENSBORO-HIGH POINT-WINSTON SALEM",
    ("NC", "CHURCHLAND"): "GREENSBORO-HIGH POINT-WINSTON SALEM",
    ("NC", "MOUNTAIN VIEW"): "CHARLOTTE",            # Catawba
    ("NC", "CANETUCK"): "WILMINGTON",                # Pender

    # --- Maryland ---
    ("MD", "WOODLAWN"): "BALTIMORE",                 # Baltimore Co
    ("MD", "FORT MEADE"): "BALTIMORE",               # Anne Arundel
    ("MD", "OVERLEA"): "BALTIMORE",
    ("MD", "MT AIRY"): "BALTIMORE",                  # Carroll
    ("MD", "MOUNT AIRY"): "BALTIMORE",
    ("MD", "ELDERSBURG"): "BALTIMORE",               # Carroll
    ("MD", "LINTHICUM"): "BALTIMORE",                # Anne Arundel
    ("MD", "SPARKS"): "BALTIMORE",                   # Baltimore Co
    ("MD", "LANDOVER"): "WASHINGTON, DC",            # Prince George's

    # --- Virginia ---
    ("VA", "MCLEAN"): "WASHINGTON, DC",              # Fairfax
    ("VA", "TYSONS"): "WASHINGTON, DC",
    ("VA", "LANGLEY"): "WASHINGTON, DC",
    ("VA", "LAKE RIDGE"): "WASHINGTON, DC",          # Prince William
    ("VA", "BELVIEW"): "RICHMOND",                   # likely Belvew

    # --- South Dakota ---
    ("SD", "RAPID VALLEY"): "RAPID CITY",
    ("SD", "MCLAUGHLIN"): "MINOT-BISMARK-DICKINSON-GLENDIVE",  # Standing Rock area

    # --- North Dakota ---
    ("ND", "WOOD LAKE"): "MINOT-BISMARK-DICKINSON-GLENDIVE",
    ("ND", "DEVILS LAKE"): "FARGO-MOORHEAD",
    ("ND", "STANDING ROCK RESERVATION"): "MINOT-BISMARK-DICKINSON-GLENDIVE",

    # --- Other states ---
    ("OH", "MORAINE"): "DAYTON",                     # Montgomery
    ("OH", "MT AUBURN"): "CINCINNATI",
    ("OH", "MOUNT AUBURN"): "CINCINNATI",
    ("OH", "FRANKLINTON"): "COLUMBUS, OH",
    ("OH", "HILLTOP"): "COLUMBUS, OH",
    ("OH", "ROWSBURG"): "CLEVELAND",                 # Ashland
    ("OH", "READING"): "CINCINNATI",
    ("OH", "WYOMING"): "CINCINNATI",
    ("OH", "LIBERTY"): "YOUNGSTOWN",                 # Trumbull (best guess)
    ("OH", "BLENDON TOWNSHIP"): "COLUMBUS, OH",      # Franklin
    ("OH", "MIFFLIN TOWNSHIP"): "COLUMBUS, OH",      # Franklin
    ("OH", "HOWLAND TOWNSHIP"): "YOUNGSTOWN",        # Trumbull
    ("OH", "SAYBROOK TOWNSHIP"): "CLEVELAND",        # Ashtabula
    ("OH", "LEROY TOWNSHIP"): "CLEVELAND",           # Lake
    ("OH", "NEW LYME TOWNSHIP"): "CLEVELAND",        # Ashtabula
    ("OH", "COLEBROOK TOWNSHIP"): "CLEVELAND",       # Ashtabula
    ("OH", "ST CLAIR TOWNSHIP"): "CINCINNATI",       # Butler
    ("OH", "WEBSTER TOWNSHIP"): "COLUMBUS, OH",      # best guess

    # --- Michigan townships ---
    ("MI", "COLUMBIA TOWNSHIP"): "DETROIT",          # multiple but Jackson Co is Detroit
    ("MI", "ROXAND TOWNSHIP"): "LANSING",
    ("MI", "BLOOMFIELD TOWNSHIP"): "DETROIT",
    ("MI", "CATO TOWNSHIP"): "GRAND RAPIDS-KALAMAZOO-BATTLE CREEK",
    ("MI", "ALGOMA TOWNSHIP"): "GRAND RAPIDS-KALAMAZOO-BATTLE CREEK",
    ("MI", "PAVILION TOWNSHIP"): "GRAND RAPIDS-KALAMAZOO-BATTLE CREEK",
    ("MI", "PENNFIELD TOWNSHIP"): "GRAND RAPIDS-KALAMAZOO-BATTLE CREEK",
    ("MI", "BAGLEY TOWNSHIP"): "TRAVERSE CITY-CADILLAC",
    ("MI", "BEAVER TOWNSHIP"): "GRAND RAPIDS-KALAMAZOO-BATTLE CREEK",
    ("MI", "BENNINGTON TOWNSHIP"): "LANSING",
    ("MI", "ELLIS TOWNSHIP"): "TRAVERSE CITY-CADILLAC",
    ("MI", "MONTEREY TOWNSHIP"): "GRAND RAPIDS-KALAMAZOO-BATTLE CREEK",
    ("MI", "BEAVER CREEK TOWNSHIP"): "TRAVERSE CITY-CADILLAC",
    ("MI", "NORWICH TOWNSHIP"): "TRAVERSE CITY-CADILLAC",
    ("MI", "HAGAR TOWNSHIP"): "SOUTH BEND-ELKHART",
    ("MI", "EXETER TOWNSHIP"): "DETROIT",
    ("MI", "JEFFERSON TOWNSHIP"): "DETROIT",
    ("MI", "EXETER TOWNSHIP"): "DETROIT",
    ("MI", "ECKFORD TOWNSHIP"): "GRAND RAPIDS-KALAMAZOO-BATTLE CREEK",
    ("MI", "HEATH TOWNSHIP"): "GRAND RAPIDS-KALAMAZOO-BATTLE CREEK",
    ("MI", "BLACKMAN TOWNSHIP"): "DETROIT",
    ("MI", "GEORGETOWN TOWNSHIP"): "GRAND RAPIDS-KALAMAZOO-BATTLE CREEK",
    ("MI", "NILES CHARTER TOWNSHIP"): "SOUTH BEND-ELKHART",
    ("MI", "ORANGEVILLE TOWNSHIP"): "GRAND RAPIDS-KALAMAZOO-BATTLE CREEK",
    ("MI", "BENTON TOWNSHIP"): "SOUTH BEND-ELKHART",
    ("MI", "FAIR PLAIN"): "SOUTH BEND-ELKHART",      # Berrien

    # --- Other ---
    ("WV", "NUTTER FORT"): "CLARKSBURG-WESTON",      # Harrison
    ("WV", "SCARBO"): "CHARLESTON-HUNTINGTON",
    ("AR", "HOT SPRINGS"): "LITTLE ROCK-PINE BLUFF",
    ("AR", "HELENA WEST HELENA"): "MEMPHIS",
    ("AR", "FORMOSA"): "LITTLE ROCK-PINE BLUFF",
    ("AR", "LONE ROCK"): "LITTLE ROCK-PINE BLUFF",
    ("AR", "DEVALLS BLUFF"): "LITTLE ROCK-PINE BLUFF",
    ("LA", "TERRYTOWN"): "NEW ORLEANS",
    ("LA", "GOODBEE"): "NEW ORLEANS",
    ("LA", "TREME"): "NEW ORLEANS",
    ("LA", "AVONDALE"): "NEW ORLEANS",
    ("LA", "WHITEHALL"): "NEW ORLEANS",
    ("LA", "WEST OUACHITA"): "MONROE-EL DORADO",
    ("MS", "ST MARTIN"): "BILOXI-GULFPORT-PASCAGOULA",      # Jackson (gulf coast; Biloxi DMA)
    ("MS", "SAINT MARTIN"): "BILOXI-GULFPORT-PASCAGOULA",
    ("MS", "BARTON"): "GREENWOOD-GREENVILLE",
    ("MS", "LOOXAHOMA"): "MEMPHIS",                  # Tate
    ("AL", "BARNWELL"): "MOBILE-PENSACOLA",
    ("AL", "ELSANOR"): "MOBILE-PENSACOLA",           # Baldwin
    ("AL", "MALBIS"): "MOBILE-PENSACOLA",            # Baldwin
    ("AL", "PRICEVILLE"): "HUNTSVILLE-DECATUR-FLORENCE",
    ("AL", "HAYNESVILLE"): "MONTGOMERY-SELMA",
    ("AL", "SKYLINE"): "HUNTSVILLE-DECATUR-FLORENCE",
    ("OK", "NORWOOD"): "OKLAHOMA CITY",
    ("OK", "BYNG"): "SHERMAN-DENISON TX and ADA-ARDMORE OK",
    ("OK", "PORTEAU"): "FT. SMITH-FAYETTEVILLE",
    ("OK", "PINK"): "OKLAHOMA CITY",
    ("OK", "KENWOOD"): "TULSA",
    ("OK", "FORT SMITH"): "FT. SMITH-FAYETTEVILLE",  # data error, Fort Smith is AR but tagged OK
    ("OK", "THE VILLAGE"): "OKLAHOMA CITY",
    ("NV", "GARDNERVILLE RANCHOS"): "RENO",
    ("NV", "SPANISH SPRINGS"): "RENO",
    ("NV", "STEAD"): "RENO",
    ("NV", "SUMMERLIN"): "LAS VEGAS",
    ("NV", "SUNRIDGE"): "RENO",
    ("NV", "PYRAMID LAKE"): "RENO",
    ("NV", "GOLDEN VALLEY"): "RENO",
    ("NV", "LAKE MEAD"): "LAS VEGAS",
    ("ME", "SMYRNA"): "BANGOR",
    ("ME", "WALES"): "PORTLAND-AUBURN",
    ("ME", "RANGELEY PLANTATION"): "PORTLAND-AUBURN",
    ("ME", "CHELSEA"): "PORTLAND-AUBURN",
    ("VT", "BOLTON"): "BURLINGTON-PLATTSBURGH",
    ("NH", "DALTON"): "BURLINGTON-PLATTSBURGH",
    ("NH", "KENSINGTON"): "BOSTON",
    ("DE", "STANTON"): "PHILADELPHIA",
    ("WA", "FREDERICKSON"): "SEATTLE-TACOMA",
    ("WA", "SHORELINE"): "SEATTLE-TACOMA",
    ("WA", "ELK PLAIN"): "SEATTLE-TACOMA",
    ("WA", "EBEY ISLAND"): "SEATTLE-TACOMA",
    ("WA", "HILLYARD"): "SPOKANE",
    ("WA", "ALDERWOOD MANOR"): "SEATTLE-TACOMA",
    ("WA", "MUCKLESHOOT INDIAN RESERVATION"): "SEATTLE-TACOMA",
    ("WA", "KENT STATION"): "SEATTLE-TACOMA",
    ("WA", "LEWISTON"): "SPOKANE",                   # Asotin (data tag may be wrong, ID line)
    ("OR", "VALLEY FALLS"): "EUGENE",
    ("OR", "KING CITY"): "PORTLAND, OR",
    ("ID", "RIDDLE"): "BOISE",                       # Owyhee
    ("MT", "FISH CREEK"): "MISSOULA",
    ("MT", "FORT BELKNAP"): "GREAT FALLS",
    ("WY", "SADDLE RIDGE"): "CASPER-RIVERTON",
    ("MN", "OTSEGO"): "MINNEAPOLIS-ST. PAUL",
    ("IL", "EAST CAPE GIRARDEAU"): "PADUCAH-C.GIRD-HARBG-MT VN",
    ("IL", "DALTON"): "CHICAGO",                     # Calumet area
    ("IL", "ELK GROVE"): "CHICAGO",
    ("IL", "BEACH PARK"): "CHICAGO",
    ("IL", "PORT BARRINGTON"): "CHICAGO",
    ("IL", "LAKEMOOR"): "CHICAGO",
    ("IL", "SHAWNEE NATIONAL FOREST"): "PADUCAH-C.GIRD-HARBG-MT VN",
    ("IL", "MT CARMEL"): "EVANSVILLE",
    ("IL", "MOUNT CARMEL"): "EVANSVILLE",
    ("IL", "EAST ST LOUIS"): "ST. LOUIS",
    ("IN", "SOUTH HAVEN"): "SOUTH BEND-ELKHART",
    ("IN", "GERMAN TOWNSHIP"): "INDIANAPOLIS",       # multiple — best guess
    ("IN", "NEW PITTSBURG"): "INDIANAPOLIS",
    ("MO", "LEE S SUMMIT"): "KANSAS CITY",           # apostrophe stripped
    ("MO", "LEES SUMMIT"): "KANSAS CITY",
    ("MO", "SUGAR CREEK"): "KANSAS CITY",
    ("MO", "BLUE SUMMIT"): "KANSAS CITY",
    ("MO", "OLD MINES"): "ST. LOUIS",
    ("MO", "LAKESHIRE"): "ST. LOUIS",
    ("MO", "AFTON"): "ST. LOUIS",
    ("MO", "NORTH ST LOUIS"): "ST. LOUIS",
    ("MO", "MCDOWELL"): "SPRINGFIELD, MO",
    ("MO", "BIG BEAR"): "JOPLIN-PITTSBURG",
    ("MO", "STOCKTON LAKE"): "SPRINGFIELD, MO",
    ("MO", "WELDON SPRING"): "ST. LOUIS",
    ("MO", "COTTER"): "SPRINGFIELD, MO",
    ("NY", "PHILADEPHIA"): "WATERTOWN-CARTHAGE",     # ambiguity — skip
    ("SC", "EDMUND"): "COLUMBIA, SC",                # Lexington
    ("SC", "JAMES ISLAND"): "CHARLESTON, SC",
    ("SC", "WEST ASHLEY"): "CHARLESTON, SC",
    ("SC", "INDIAN LAND"): "CHARLOTTE",              # Lancaster
    ("SC", "SUN CITY"): "SAVANNAH",                  # Beaufort (Sun City Hilton Head; Savannah DMA)
    ("SC", "CAMP CROFT"): "GREENVILLE-SPARTANBURG-ASHEVILLE",
    ("NM", "MEADOWLAKE"): "ALBUQUERQUE-SANTA FE",
    ("NM", "PUEBLO OF LAGUNA"): "ALBUQUERQUE-SANTA FE",
    ("NM", "LAGUNA PUEBLO"): "ALBUQUERQUE-SANTA FE",
    ("NM", "TAOS PUEBLO"): "ALBUQUERQUE-SANTA FE",
    ("NM", "ELDORADO"): "ALBUQUERQUE-SANTA FE",
    ("NM", "VENTANA RANCH"): "ALBUQUERQUE-SANTA FE",
    ("NM", "NASCHITTI"): "ALBUQUERQUE-SANTA FE",
    ("NM", "ESPANOLA"): "ALBUQUERQUE-SANTA FE",      # accent stripped

    # --- Final long-tail cleanups ---
    ("TN", "WEST KNOX"): "KNOXVILLE",                # Knox County CDP
    ("CA", "GLEN VALLEY"): "LOS ANGELES",            # San Bernardino CDP
    ("CO", "ARAPHOE COUNTY"): "DENVER",              # typo of Arapahoe
    ("NC", "SWAN QUARTER"): "GREENVILLE-NEW BERN-WASHINGTON",  # Hyde
    ("MI", "OTTO TOWNSHIP"): "GRAND RAPIDS-KALAMAZOO-BATTLE CREEK",
    # PA townships with multiple-county ambiguity — best-guess defaults
    ("PA", "CANAAN TOWNSHIP"): "WILKES BARRE-SCRANTON",   # Wayne
    ("PA", "ROSS TOWNSHIP"): "PITTSBURGH",                # Allegheny
    ("PA", "MAHONING TOWNSHIP"): "WILKES BARRE-SCRANTON", # Carbon/Columbia/Montour
    ("PA", "FOSTER TOWNSHIP"): "WILKES BARRE-SCRANTON",   # Luzerne
    ("PA", "NORTH MIDDLETON"): "HARRISBURG-LANCASTER-LEBANON-YORK",  # Cumberland
    ("PA", "FAWN TOWNSHIP"): "PITTSBURGH",                # Allegheny
    ("PA", "JORDAN TOWNSHIP"): "JOHNSTOWN-ALTOONA",       # Clearfield/Lycoming/Northumberland
    ("PA", "CENTER TOWNSHIP"): "PITTSBURGH",              # Beaver/Butler
    ("PA", "FREEHOLD TOWNSHIP"): "ERIE",                  # Warren County PA (NW PA; Erie DMA)
}


# ---------- SPLIT-COUNTY CITY OVERRIDES ----------

# Counties flagged by the share_intercept field in countyID_dmaID.dta as
# straddling DMAs. The reference county→DMA table (alex-patton) collapses each
# county to a single DMA, which silently miscodes cities on the wrong side of
# the split — e.g. western Riverside cities (Riverside, Hemet, Corona) land in
# PALM SPRINGS when they should be LOS ANGELES. These per-city overrides
# correct the assignment using Nielsen DMA boundaries. The second tuple element
# is the alternate DMA, used to populate the secondary market column.
# This dict is consulted EARLY in the resolver — before the reference lookup —
# because for these counties the reference data is unreliable.
SPLIT_COUNTY_CITY_OVERRIDES = {
    # Riverside County, CA — alex-patton assigns whole county to PALM SPRINGS;
    # actually western Riverside is LOS ANGELES DMA, only Coachella Valley is PALM SPRINGS.
    ("CA", "RIVERSIDE"):          ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "CORONA"):             ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "MORENO VALLEY"):      ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "HEMET"):              ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "MURRIETA"):           ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "TEMECULA"):           ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "LAKE ELSINORE"):      ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "PERRIS"):             ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "BANNING"):            ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "BEAUMONT"):           ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "NORCO"):              ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "WILDOMAR"):           ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "MENIFEE"):            ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "SUN CITY"):           ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "SAN JACINTO"):        ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "CALIMESA"):           ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "MIRA LOMA"):          ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "HOMELAND"):           ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "WINCHESTER"):         ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "AGUANGA"):            ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "EASTVALE"):           ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "JURUPA VALLEY"):      ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "ANZA"):               ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "IDYLLWILD"):          ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "MEAD VALLEY"):        ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "NUEVO"):              ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "LAKEVIEW"):           ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "GOOD HOPE"):          ("LOS ANGELES", "PALM SPRINGS"),
    ("CA", "ROMOLAND"):           ("LOS ANGELES", "PALM SPRINGS"),
    # Coachella Valley → PALM SPRINGS primary, LOS ANGELES secondary
    ("CA", "PALM SPRINGS"):       ("PALM SPRINGS", "LOS ANGELES"),
    ("CA", "INDIO"):              ("PALM SPRINGS", "LOS ANGELES"),
    ("CA", "CATHEDRAL CITY"):     ("PALM SPRINGS", "LOS ANGELES"),
    ("CA", "RANCHO MIRAGE"):      ("PALM SPRINGS", "LOS ANGELES"),
    ("CA", "LA QUINTA"):          ("PALM SPRINGS", "LOS ANGELES"),
    ("CA", "PALM DESERT"):        ("PALM SPRINGS", "LOS ANGELES"),
    ("CA", "INDIAN WELLS"):       ("PALM SPRINGS", "LOS ANGELES"),
    ("CA", "DESERT HOT SPRINGS"): ("PALM SPRINGS", "LOS ANGELES"),
    ("CA", "COACHELLA"):          ("PALM SPRINGS", "LOS ANGELES"),
    ("CA", "MECCA"):              ("PALM SPRINGS", "LOS ANGELES"),
    ("CA", "THERMAL"):            ("PALM SPRINGS", "LOS ANGELES"),
    ("CA", "WHITEWATER"):         ("PALM SPRINGS", "LOS ANGELES"),
    ("CA", "CABAZON"):            ("PALM SPRINGS", "LOS ANGELES"),
    ("CA", "BERMUDA DUNES"):      ("PALM SPRINGS", "LOS ANGELES"),
    ("CA", "THOUSAND PALMS"):     ("PALM SPRINGS", "LOS ANGELES"),
    ("CA", "BLYTHE"):             ("PALM SPRINGS", "LOS ANGELES"),

    # Kern County, CA — eastern Mojave Desert cities are LOS ANGELES DMA, not BAKERSFIELD.
    ("CA", "MOJAVE"):             ("LOS ANGELES", "BAKERSFIELD"),
    ("CA", "CALIFORNIA CITY"):    ("LOS ANGELES", "BAKERSFIELD"),
    ("CA", "ROSAMOND"):           ("LOS ANGELES", "BAKERSFIELD"),
    ("CA", "BORON"):              ("LOS ANGELES", "BAKERSFIELD"),
    ("CA", "INYOKERN"):           ("LOS ANGELES", "BAKERSFIELD"),
    ("CA", "RIDGECREST"):         ("LOS ANGELES", "BAKERSFIELD"),
    ("CA", "EDWARDS"):            ("LOS ANGELES", "BAKERSFIELD"),
    ("CA", "NORTH EDWARDS"):      ("LOS ANGELES", "BAKERSFIELD"),

    # El Dorado County, CA — Lake Tahoe basin is RENO DMA; rest of county is Sacramento.
    ("CA", "SOUTH LAKE TAHOE"):   ("RENO", "SACRAMENTO-STOCKTON"),
    ("CA", "MEYERS"):             ("RENO", "SACRAMENTO-STOCKTON"),

    # Lea County, NM — alex-patton wrongly assigns ALBUQUERQUE; the Permian Basin
    # corner is ODESSA-MIDLAND DMA per Nielsen.
    ("NM", "HOBBS"):              ("ODESSA-MIDLAND", "ALBUQUERQUE-SANTA FE"),
    ("NM", "JAL"):                ("ODESSA-MIDLAND", "ALBUQUERQUE-SANTA FE"),
    ("NM", "LOVINGTON"):          ("ODESSA-MIDLAND", "ALBUQUERQUE-SANTA FE"),
    ("NM", "EUNICE"):             ("ODESSA-MIDLAND", "ALBUQUERQUE-SANTA FE"),
    ("NM", "TATUM"):              ("ODESSA-MIDLAND", "ALBUQUERQUE-SANTA FE"),
}


# ---------- DOWNLOAD ----------

def download_if_missing(url, path, label):
    if not os.path.exists(path):
        print(f"Downloading {label}...")
        r = requests.get(url)
        r.raise_for_status()
        with open(path, 'wb') as f:
            f.write(r.content)
        print(f"  saved to {path}")


# ---------- NORMALIZATION ----------

def _token(s):
    """Uppercase, alphanumeric+spaces only, collapse whitespace, strip diacritics."""
    if not isinstance(s, str):
        return ''
    # Normalize accents: ñ→n, é→e, ç→c, etc.
    s = unicodedata.normalize('NFKD', s)
    s = ''.join(c for c in s if not unicodedata.combining(c))
    # Map common confusable Cyrillic/Greek letters to ASCII (e.g. "Еasley" with Cyrillic Е)
    s = s.translate(str.maketrans({
        'А': 'A', 'В': 'B', 'Е': 'E', 'К': 'K', 'М': 'M', 'Н': 'H',
        'О': 'O', 'Р': 'P', 'С': 'C', 'Т': 'T', 'Х': 'X', 'У': 'Y',
        'а': 'a', 'е': 'e', 'о': 'o', 'р': 'p', 'с': 'c', 'у': 'y', 'х': 'x',
    }))
    s = s.upper().strip()
    s = re.sub(r'[^A-Z0-9 ]', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s


def normalize_county(s):
    """
    Normalize county/parish/borough names so reference datasets line up.
    Handles Saint↔St, county/parish/borough suffixes, Alaska abbreviations,
    Virginia 'City' suffix, and the DeKalb/DuPage/DeWitt/DeSoto split-word issue.
    """
    if not isinstance(s, str):
        return ''
    # Strip diacritics so "Doña Ana" → "Dona Ana"
    s = unicodedata.normalize('NFKD', s)
    s = ''.join(c for c in s if not unicodedata.combining(c))
    s = s.upper().strip()
    s = s.replace('.', ' ').replace("'", '').replace('-', ' ')
    s = re.sub(r'\d+', '', s)
    s = re.sub(r'[^A-Z ]', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    s = re.sub(r'\b(COUNTY|PARISH|BOROUGH|BOR|MUNICIPALITY|CENSUS AREA|C A)\b', '', s)
    # Saint -> St
    s = re.sub(r'\bSAINT\b', 'ST', s)
    # Drop trailing/leading 'CITY' (Virginia independent cities)
    s = re.sub(r'\bCITY\b', '', s)
    # Collapse "DE KALB" -> "DEKALB", etc. — alex-patton splits, kelvins doesn't
    s = re.sub(r'\bDE (KALB|WITT|SOTO)\b', r'DE\1', s)
    s = re.sub(r'\bDU PAGE\b', 'DUPAGE', s)
    s = re.sub(r'\bLA MOURE\b', 'LAMOURE', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s


def county_lookup_variants(county):
    """Generate alternative spellings to retry against the DMA county table."""
    out = [county]
    if 'SAINT' in county:
        out.append(county.replace('SAINT', 'ST').strip())
    if re.search(r'\bST\b', county):
        out.append(re.sub(r'\bST\b', 'SAINT', county).strip())
    # DeKalb/DuPage etc. — try both joined and split forms
    if 'DEKALB' in county:
        out.append(county.replace('DEKALB', 'DE KALB'))
    if 'DEWITT' in county:
        out.append(county.replace('DEWITT', 'DE WITT'))
    if 'DESOTO' in county:
        out.append(county.replace('DESOTO', 'DE SOTO'))
    if 'DUPAGE' in county:
        out.append(county.replace('DUPAGE', 'DU PAGE'))
    if 'LAMOURE' in county:
        out.append(county.replace('LAMOURE', 'LA MOURE'))
    # Miami-Dade ↔ Dade legacy
    if 'MIAMI DADE' in county:
        out.append('DADE')
    if county == 'DADE':
        out.append('MIAMI DADE')
    # collapse "X SUSITNA" / "X NORTH STAR" / etc. to first word for AK
    parts = county.split()
    if len(parts) >= 2:
        out.append(parts[0])
    return out


# ---------- DMA NAME TRANSLATION ----------

_STATE_NAMES_RE = re.compile(
    r'^(Alaska|Alabama|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|'
    r'Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|'
    r'Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|'
    r'New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|'
    r'South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|'
    r'Wisconsin|Wyoming)$', re.IGNORECASE
)


def parse_pd_for_location(pd_string):
    """
    Extract a county or city name from a police_departments_involved string.
    Returns ('county', name) or ('city', name) or (None, None).
    Prefers county-level matches over city-level when multiple agencies are listed.
    """
    if not isinstance(pd_string, str) or not pd_string.strip():
        return None, None

    entries = [e.strip() for e in pd_string.split(';') if e.strip()]
    cleaned = []
    for e in entries:
        e = re.sub(r',\s*[A-Z]{2}\s*$', '', e, flags=re.IGNORECASE).strip()
        cleaned.append(e)

    # Pass 1: county/parish/borough sheriff or police
    for e in cleaned:
        m = re.match(r'^(.*?)\s+(County|Parish|Borough)\b', e, re.IGNORECASE)
        if m:
            return 'county', m.group(1).strip()

    # Pass 2: city PD (skip state-level agencies)
    for e in cleaned:
        # Skip obvious state-level agencies before regex
        if re.search(r'\b(state police|state patrol|state troopers|highway patrol|state highway|'
                     r'border patrol|parks and wildlife|department of corrections|state university)\b',
                     e, re.IGNORECASE):
            continue
        m = re.match(r'^(.*?)\s+(Police Department|Department of Public Safety|Police|Marshal)\b',
                     e, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip()
            # Exclude bare state names AND things like "Delaware State"
            if candidate and not _STATE_NAMES_RE.match(candidate) \
                    and not re.search(r'\b(State|Federal|Tribal)$', candidate, re.IGNORECASE):
                return 'city', candidate

    return None, None


def parse_dma_signature(name):
    """
    Parse a DMA name into (cities_tokens, states_set).
    Handles parenthesized aliases ("Tucson (Nogales), AZ DMA" → cities=[TUCSON, NOGALES]).
    """
    n = re.sub(r'\s*DMA\s*\*?\s*$', '', str(name), flags=re.IGNORECASE).strip()
    chunks = re.split(r'\s*[-&/]\s*|\s+and\s+', n)
    cities, states = [], set()
    for chunk in chunks:
        c = chunk.strip()
        if not c:
            continue
        paren_aliases = re.findall(r'\(([^)]+)\)', c)
        c_no_parens = re.sub(r'\([^)]*\)', '', c).strip()
        if ',' in c_no_parens:
            city_part, state_part = c_no_parens.split(',', 1)
            cities.append(_token(city_part))
            states.update(re.findall(r'\b([A-Z]{2})\b', state_part.upper()))
        elif re.fullmatch(r'[A-Z]{2}', c_no_parens.upper()):
            states.add(c_no_parens.upper())
        elif c_no_parens:
            cities.append(_token(c_no_parens))
        for alias in paren_aliases:
            tok = _token(alias)
            if tok and not re.fullmatch(r'[A-Z]{2}', tok):
                cities.append(tok)
    return [c for c in cities if c], states


def build_dma_translator(user_dma_list, alex_dma_names):
    """Match each alex-patton DMA name to the best user DMA_LIST entry."""
    user_sigs = [(d, *parse_dma_signature(d)) for d in user_dma_list]
    translator = dict(MANUAL_DMA_OVERRIDES)
    unmatched = []
    for a_name in alex_dma_names:
        if a_name in translator:
            continue
        a_cities, a_states = parse_dma_signature(a_name)
        if not a_cities:
            unmatched.append(a_name)
            continue
        best, best_score = None, 0
        for u_name, u_cities, u_states in user_sigs:
            shared = set(a_cities) & set(u_cities)
            if not shared:
                continue
            score = len(shared) * 10
            if a_states and u_states:
                if a_states & u_states:
                    score += 5
                else:
                    score -= 8
            elif u_states and not a_states:
                score -= 1
            if a_cities[0] == u_cities[0]:
                score += 3
            if score > best_score:
                best_score = score
                best = u_name
        if best:
            translator[a_name] = best
        else:
            unmatched.append(a_name)
    return translator, unmatched


# ---------- RESOLVER ----------

class DMAResolver:
    def __init__(self, cities_sources, tvdma_df, user_dma_list):
        """cities_sources is a list of (df, city_col, state_col, county_col) tuples in priority order."""
        # (state, city_token) -> set of normalized county names. We keep ALL candidate
        # counties so multi-county cities (Laurel MD, Englewood FL, etc.) can be
        # disambiguated downstream rather than silently collapsed.
        self.city_to_counties = {}
        for df, city_col, state_col, county_col in cities_sources:
            if df is not None:
                self._ingest_cities(df, city_col=city_col, state_col=state_col, county_col=county_col)

        # (state, county_norm) → alex-patton DMA name
        tvdma_clean = tvdma_df[
            tvdma_df['TVDMA'].astype(str).str.contains('DMA', na=False)
        ].copy()
        tvdma_clean['_state'] = tvdma_clean['STATE_AB'].astype(str).str.upper().str.strip()
        tvdma_clean['_county'] = tvdma_clean['COUNTY'].apply(normalize_county)
        self.county_to_dma = {}
        # Index of state -> list of (county_norm, dma) for fuzzy first-word fallback
        self.counties_by_state = {}
        for _, r in tvdma_clean.iterrows():
            self.county_to_dma[(r['_state'], r['_county'])] = r['TVDMA']
            self.counties_by_state.setdefault(r['_state'], []).append((r['_county'], r['TVDMA']))

        # alex-patton DMA → user DMA
        alex_names = sorted(set(tvdma_clean['TVDMA'].dropna()))
        self.translator, untranslated = build_dma_translator(user_dma_list, alex_names)
        if untranslated:
            print(f"\n[diagnostic] {len(untranslated)} alex-patton DMAs unmatched in DMA_LIST:")
            for u in untranslated:
                print(f"    - {u}")
        # All-state list of valid two-letter codes for input validation
        self.valid_states = set(tvdma_clean['_state'].unique()) | {"DC"}

    def _ingest_cities(self, df, city_col, state_col, county_col):
        for _, r in df.iterrows():
            city = _token(r.get(city_col))
            state = str(r.get(state_col, '')).upper().strip()
            county = normalize_county(r.get(county_col))
            if not (city and state and county):
                continue
            self.city_to_counties.setdefault((state, city), set()).add(county)

    def _lookup_city_with_variants(self, state, c_token):
        """Try a chain of name variants against the city->counties index."""
        exact_counties = set(self.city_to_counties.get((state, c_token), set()))
        if exact_counties:
            return sorted(exact_counties)

        counties = set()
        # Saint/St, Fort/Ft, Mount/Mt
        variants = {
            c_token.replace('SAINT ', 'ST '),
            c_token.replace('ST ', 'SAINT '),
            c_token.replace('FORT ', 'FT '),
            c_token.replace('FT ', 'FORT '),
            re.sub(r'\bMT\b', 'MOUNT', c_token),
            re.sub(r'\bMOUNT\b', 'MT', c_token),
        }
        # Possessive: "LEE S SUMMIT" -> "LEES SUMMIT"
        variants.add(re.sub(r'\b(\w+) S\b', r'\1S', c_token))
        for v in variants:
            if v and v != c_token:
                counties.update(self.city_to_counties.get((state, v), set()))
        # Drop leading directional prefix
        m = re.match(r'^(EAST|WEST|NORTH|SOUTH)\s+(.+)$', c_token)
        if m:
            counties.update(self.city_to_counties.get((state, m.group(2).strip()), set()))
        # Drop trailing common modifier
        m = re.match(r'^(.+?)\s+(BEACH|HEIGHTS|HILLS|PARK|ESTATES|GARDENS|VALLEY|VILLAGE|GROVE|RANCH|RANCHO|FALLS|SPRINGS|LAKES?|SHORES?|ISLAND|TERRACE|PLAINS?)$', c_token)
        if m:
            counties.update(self.city_to_counties.get((state, m.group(1).strip()), set()))
        # Hyphenated compound names: try first half, then last half
        if '-' in c_token or ' ' in c_token:
            for piece in (c_token.replace('-', ' ').split(' ', 1)[0],
                          c_token.replace('-', ' ').rsplit(' ', 1)[-1]):
                p = piece.strip()
                if p:
                    counties.update(self.city_to_counties.get((state, p), set()))
        return sorted(counties)

    def _pd_county_from_string(self, pd_string):
        kind, name = parse_pd_for_location(pd_string)
        if kind != 'county':
            return None
        county = normalize_county(name)
        return county or None

    def _resolve_city_counties(self, state, city_str, c_token, pd_county=None):
        counties = self._lookup_city_with_variants(state, c_token)
        if not counties:
            return None, None

        if pd_county:
            pd_variants = set(county_lookup_variants(pd_county))
            matched_counties = [county for county in counties if county in pd_variants]
            if len(matched_counties) == 1:
                return self._county_to_user_dma(
                    state,
                    matched_counties[0],
                    source=f'city-lookup+pd-county:{city_str}',
                )

        resolved = {}
        for county in counties:
            dma, err = self._county_to_user_dma(state, county, source=f'city-lookup:{city_str}')
            if dma:
                resolved[county] = dma

        unique_dmas = sorted(set(resolved.values()))
        if len(unique_dmas) == 1:
            return unique_dmas[0], None
        if len(unique_dmas) > 1:
            details = '; '.join(f'{county}=>{resolved[county]}' for county in sorted(resolved))
            return None, f'ambiguous_city::{city_str}, {state} ({details})'

        return None, f'county_not_in_dma_db::{city_str}, {state} (city-lookup)'

    def lookup(self, city_raw, state_raw, pd_string=None, date_raw=None, name_raw=None):
        """Returns (user_dma_or_None, error_code_or_None)."""
        override_key = (str(date_raw).strip(), str(name_raw).strip())
        if override_key in INCIDENT_DMA_OVERRIDES:
            return INCIDENT_DMA_OVERRIDES[override_key], None

        # If state is missing we have nothing to anchor on
        if pd.isna(state_raw):
            return None, 'missing_state'
        state = str(state_raw).strip().upper()
        if not state:
            return None, 'missing_state'
        pd_county = self._pd_county_from_string(pd_string)

        # If city is missing/empty, try the police_departments_involved string
        if pd.isna(city_raw) or not str(city_raw).strip():
            if pd_county:
                return self._county_to_user_dma(state, pd_county, source='pd-county')
            kind, name = parse_pd_for_location(pd_string)
            if kind == 'city':
                # Re-enter via the standard city path
                return self.lookup(name, state, pd_string=None)
            return None, 'missing_city_no_pd_match'

        city_str = str(city_raw).strip()

        # Strip trailing ", ST" if user wrote "Lakewood, CO" in the city field
        m = re.match(r'^(.*?),\s*([A-Z]{2})\s*$', city_str, re.IGNORECASE)
        if m:
            city_str = m.group(1).strip()

        raw_token = _token(city_str)

        # County-style entries: "X County" / "X Parish" / "X Borough" -> look up county directly
        county_match = re.match(r'^(.*?)\s+(COUNTY|PARISH|BOROUGH)\s*$', city_str, re.IGNORECASE)
        if county_match:
            county = normalize_county(county_match.group(1))
            return self._county_to_user_dma(state, county, source=f'county-style:{city_str}')

        # Township entries: "X Township" -> strip suffix and look up the city
        twp_match = re.match(r'^(.*?)\s+(TOWNSHIP|TWP)\s*$', city_str, re.IGNORECASE)
        if twp_match:
            city_str = twp_match.group(1).strip()

        c_token = _token(city_str)

        # NYC borough special-case
        if c_token in NYC_BOROUGHS:
            st, cty = NYC_BOROUGHS[c_token]
            return self._county_to_user_dma(st, cty, source=f'nyc-borough:{c_token}')

        # Split-county override: fires before reference lookup because the reference
        # county→DMA table flattens these counties to a single DMA, which miscodes
        # cities on the wrong side of the split.
        split = SPLIT_COUNTY_CITY_OVERRIDES.get((state, c_token)) \
                or SPLIT_COUNTY_CITY_OVERRIDES.get((state, raw_token))
        if split:
            return split[0], None

        # Standard path: city -> counties, using PD county to break ties when available.
        dma, err = self._resolve_city_counties(state, city_str, c_token, pd_county=pd_county)
        if dma or (err and not err.startswith('city_not_found')):
            return dma, err

        # Last-resort: maybe the user typed a county name in the city field
        # (e.g., "East Baton Rouge, LA" - that's a parish, not a city).
        possible_county = normalize_county(city_str)
        if possible_county and (state, possible_county) in self.county_to_dma:
            return self._county_to_user_dma(state, possible_county, source=f'city-as-county:{city_str}')

        # If the city path did not land anywhere, PD county is the next-best concrete signal.
        if pd_county:
            return self._county_to_user_dma(state, pd_county, source=f'pd-county-fallback:{city_str}')

        # CITY_OVERRIDES are intentionally last: they are manual guesses for missing data,
        # not evidence that should outrank reference data or PD counties.
        if (state, raw_token) in CITY_OVERRIDES:
            return CITY_OVERRIDES[(state, raw_token)], None
        if (state, c_token) in CITY_OVERRIDES:
            return CITY_OVERRIDES[(state, c_token)], None

        return None, f'city_not_found::{city_str}, {state}'

    def secondary_dma(self, city_raw, state_raw):
        """Returns the alternate DMA for cities in counties that straddle DMAs, else None.
        Populates closest_markets_secondary so analyses sensitive to fringe coverage can
        consider neighboring markets — relevant only for split-county incidents."""
        if pd.isna(city_raw) or pd.isna(state_raw):
            return None
        state = str(state_raw).strip().upper()
        city_str = str(city_raw).strip()
        if not state or not city_str:
            return None
        m = re.match(r'^(.*?),\s*([A-Z]{2})\s*$', city_str, re.IGNORECASE)
        if m:
            city_str = m.group(1).strip()
        raw_token = _token(city_str)
        twp_match = re.match(r'^(.*?)\s+(TOWNSHIP|TWP)\s*$', city_str, re.IGNORECASE)
        if twp_match:
            city_str = twp_match.group(1).strip()
        c_token = _token(city_str)
        split = SPLIT_COUNTY_CITY_OVERRIDES.get((state, c_token)) \
                or SPLIT_COUNTY_CITY_OVERRIDES.get((state, raw_token))
        return split[1] if split else None

    def _county_to_user_dma(self, state, county, source):
        # Manual county→DMA overrides (DC, post-snapshot county changes)
        if (state, county) in COUNTY_DIRECT_DMA:
            user_dma = COUNTY_DIRECT_DMA[(state, county)]
            return (user_dma, None) if user_dma else (None, f'unmeasured_county::{county}, {state}')

        alex_dma = None
        for v in county_lookup_variants(county):
            if (state, v) in self.county_to_dma:
                alex_dma = self.county_to_dma[(state, v)]
                break
        if not alex_dma:
            # Fuzzy fallback: same first word, same state. Handles AK abbreviations
            # like "Fairbanks North Star" vs "Fairbanks No Star".
            our_first = county.split()[0] if county else ''
            if our_first:
                hits = [
                    (c, d) for c, d in self.counties_by_state.get(state, [])
                    if c.split() and c.split()[0] == our_first
                ]
                unique_dmas = {d for _, d in hits}
                if len(unique_dmas) == 1:
                    alex_dma = next(iter(unique_dmas))
        if not alex_dma:
            return None, f'county_not_in_dma_db::{county}, {state} ({source})'

        user_dma = self.translator.get(alex_dma)
        if not user_dma:
            return None, f'untranslated_dma::{alex_dma}'
        return user_dma, None


# ---------- MAIN ----------

def main():
    download_if_missing(CITY_DB_URL, CITY_DB_FILE, "kelvins US Cities (~2MB)")
    download_if_missing(CITY_DB2_URL, CITY_DB2_FILE, "grammakov US Cities (~3MB)")
    download_if_missing(CITY_DB3_URL, CITY_DB3_FILE, "scpike ZIP-county (~1MB)")
    download_if_missing(TVDMA_URL, TVDMA_FILE, "Nielsen TV DMA by County (~150KB)")

    print("Loading reference data...")
    cities_primary = pd.read_csv(CITY_DB_FILE)
    cities_secondary = pd.read_csv(CITY_DB2_FILE, sep='|')
    cities_tertiary = pd.read_csv(CITY_DB3_FILE)
    tvdma_df = pd.read_csv(TVDMA_FILE)

    print(f"Loading input data from: {INPUT_CSV}")
    try:
        df = pd.read_csv(INPUT_CSV)
    except FileNotFoundError:
        print(f"Error: input file not found at {INPUT_CSV}")
        return

    resolver = DMAResolver(
        [
            (cities_primary, 'CITY', 'STATE_CODE', 'COUNTY'),
            (cities_secondary, 'City', 'State short', 'County'),
            (cities_tertiary, 'city', 'state_abbr', 'county'),
        ],
        tvdma_df,
        DMA_LIST,
    )
    print(f"\nProcessing {len(df)} rows...\n")

    markets, errors, secondaries = [], [], []
    for idx, row in df.iterrows():
        dma, err = resolver.lookup(
            row.get('city'),
            row.get('state'),
            pd_string=row.get('police_departments_involved'),
            date_raw=row.get('date'),
            name_raw=row.get('name'),
        )
        markets.append(dma)
        errors.append(err)
        secondaries.append(resolver.secondary_dma(row.get('city'), row.get('state')))
        if (idx + 1) % 5000 == 0:
            print(f"  processed {idx + 1}/{len(df)}")

    df['closest_markets'] = markets
    df['closest_markets_secondary'] = secondaries

    matched = sum(1 for m in markets if m)
    print(f"\nMatched {matched}/{len(df)} rows ({100*matched/len(df):.1f}%).")

    fail_kinds = Counter(e.split('::')[0] for e in errors if e)
    if fail_kinds:
        print("\nFailure breakdown:")
        for kind, n in fail_kinds.most_common():
            print(f"  {kind}: {n}")

    unresolved = Counter(
        (row['city'], row['state'])
        for (_, row), e in zip(df.iterrows(), errors)
        if e and (e.startswith('city_not_found') or e.startswith('county_not_in_dma_db'))
    )
    if unresolved:
        print("\nTop 20 unresolved (city, state):")
        for (c, s), n in unresolved.most_common(20):
            print(f"  {n:5d} × {c}, {s}")

    df.to_csv(OUTPUT_CSV, index=False)
    print(f"\nSaved augmented data to {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
