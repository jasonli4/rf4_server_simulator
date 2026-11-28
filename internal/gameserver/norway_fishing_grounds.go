package gameserver

// These grids contain the printed numbers and make better query recommendations
// than grids which only overlap the edge of a bank or depression.
func norwayFishingGroundCenter(zone int) bool {
	switch zone {
	case 78, 95, 143, 150, 154, 186, 188, 198, 247, 252, 258, 273:
		return true
	default:
		return false
	}
}

func norwayFishingGroundForLoc(loc string) int {
	zone, _ := sonarZoneFromLoc(loc)
	return norwayFishingGround(zone)
}

// norwayFishingGround maps the client's loc12_N sonar grid to the fishing
// ground printed on the 4.0.25034 paper map. The mapping uses grids covering
// the labeled banks and depressions. Zero means no mapped ground.
func norwayFishingGround(zone int) int {
	switch zone {
	case 143, 144, 159, 160:
		return 30
	case 179, 180, 181, 197, 198, 199, 214, 215, 216:
		return 34
	case 243, 244, 245, 257, 258, 259, 269, 270:
		return 41
	case 167, 168, 185, 186, 203, 204, 221:
		return 55
	case 95, 96, 97, 106, 107, 108, 109, 120, 121:
		return 75
	case 236, 237, 250, 251, 252, 253, 265, 266:
		return 80
	case 78:
		return 119
	case 188, 247, 273:
		return 120
	case 150, 166:
		return 170
	case 138, 153, 154, 170:
		return 215
	default:
		return 0
	}
}
