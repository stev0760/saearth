// Definitions plugin-sdk expects from the build of a San Andreas (1.0 US) plugin.
// Force-included by build.py; mirrors what the SDK project generator sets. The flags
// carry the value 1, as a /D compiler option would give them: the SDK tests some of
// them with #if.

#pragma once

#define GTASA 1
#define PLUGIN_SGV_10US 1
#define RW 1
#define _CRT_NON_CONFORMING_SWPRINTFS 1

#define TARGET_NAME "saearth"
#define GTAGAME_NAME "San Andreas"
#define GTAGAME_ABBR "SA"
#define GTAGAME_ABBRLOW "sa"
#define GTAGAME_PROTAGONISTNAME "CJ"
#define GTAGAME_CITYNAME "San Andreas"
