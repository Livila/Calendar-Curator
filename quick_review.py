from PIL import ImageFilter, ImageOps, ImageStat

def quality_score(image):
    """Fast technical heuristic. Higher is better, on a 0–10 scale."""
    return score_gray(ImageOps.exif_transpose(image).convert("L"))


def score_gray(gray):
    """Score an oriented grayscale image, reducing it in place."""
    gray.thumbnail((256, 256))
    if min(gray.size) < 3:
        return 0.0
    stats = ImageStat.Stat(gray)
    brightness = stats.mean[0]
    contrast = stats.stddev[0]
    edges = ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).mean[0]
    exposure = max(0.0, 1.0 - abs(brightness - 127.5) / 127.5)
    sharpness = min(1.0, edges / 45.0)
    contrast_score = min(1.0, contrast / 55.0)
    return round(10 * (0.50 * sharpness + 0.30 * exposure + 0.20 * contrast_score), 2)
