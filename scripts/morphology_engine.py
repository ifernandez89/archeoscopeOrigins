"""Shape descriptors on a native 10 m patch. Scores describe patterns, not age."""
import numpy as np
from scipy import ndimage as ndi
from skimage.measure import label, regionprops, perimeter_crofton
from skimage.morphology import skeletonize


def correlation(a, b):
    use = np.isfinite(a) & np.isfinite(b)
    if use.sum() < 30:
        return 0.
    a, b = a[use], b[use]
    a, b = a-a.mean(), b-b.mean()
    return max(0., float(a@b/max(np.linalg.norm(a)*np.linalg.norm(b), 1e-12)))


def describe(image):
    """Use full patches only, with at least 80% valid optical pixels."""
    z = np.asarray(image, dtype=float)
    if z.shape != (30,30):
        raise ValueError("Expected 30 by 30 native pixels")
    valid = np.isfinite(z)
    if valid.mean() < .8:
        return None
    # Keep percentile ties invariant under radiometric gain and offset.
    values = z[valid]
    span = np.ptp(values)
    z = (z-values.min())/(span if span else 1.)
    y,x = np.indices(z.shape)
    design = np.stack([np.ones_like(x),x,y],axis=-1)
    fit = np.linalg.lstsq(design[valid],z[valid],rcond=None)[0]
    residual = z-design@fit
    smooth = ndi.gaussian_filter(np.where(valid,residual,0.), .85)
    smooth /= np.maximum(ndi.gaussian_filter(valid.astype(float), .85),1e-8)
    smooth = np.round(smooth,12)
    gy,gx = np.gradient(smooth)
    amp = np.hypot(gx,gy)
    interior = ndi.binary_erosion(valid)
    edges = interior & (amp >= max(1e-7,np.percentile(amp[interior],75)))
    theta = np.arctan2(gy[edges],gx[edges])
    alignment = orthogonal = continuity = junctions = orientation = 0.
    if len(theta):
        weights = amp[edges]
        m2,m4 = [np.average(np.exp(1j*n*theta),weights=weights) for n in (2,4)]
        alignment = abs(m2)
        orthogonal = max(0., abs(m4)-alignment)
        orientation = float(np.degrees(np.angle(m4)/4)%90)
        skeleton = skeletonize(edges)
        groups = label(skeleton,connectivity=2)
        continuity = np.bincount(groups[skeleton]).max()/skeleton.sum()
        degree = ndi.convolve(skeleton.astype(int),np.ones((3,3),int),mode="constant")-1
        junctions = int(label((degree>=3)&skeleton).max())
    smooth[~valid] = np.nan
    repeat = []
    for axis in (0,1):
        a = np.moveaxis(smooth,axis,0)
        ac = [correlation(a[h:],a[:-h]) for h in range(1,13)]
        repeat.extend(ac[j]-min(ac[:j]) for j in range(3,len(ac)))
    symmetry = correlation(smooth,smooth[::-1,::-1])
    rectangularity = circularity = 0.
    for sign in (1,-1):
        field = sign*smooth
        mask = field > max(1e-7,np.nanpercentile(field,75))
        for obj in regionprops(label(mask)):
            if obj.area<12 or 0 in obj.bbox[:2] or 30 in obj.bbox[2:]:
                continue
            # Exclude components whose boundary touches invalid data.
            y0,x0,y1,x1 = obj.bbox
            if not valid[y0-1:y1+1,x0-1:x1+1][ndi.binary_dilation(np.pad(obj.image,1))].all():
                continue
            rectangularity = max(rectangularity,float(obj.extent))
            circularity = max(circularity,min(1.,4*np.pi*obj.area/perimeter_crofton(obj.image)**2))
    features = dict(angular=max(alignment,orthogonal),continuity=continuity,
                    repetition=max(0.,max(repeat)),symmetry=symmetry,
                    shape=max(rectangularity,circularity))
    return dict(score=float(np.mean(list(features.values()))),**features,
                valid_fraction=float(valid.mean()),alignment=alignment,orthogonality=orthogonal,
                orientation_deg=orientation if len(theta) else None, junctions=int(junctions),
                rectangularity=rectangularity,circularity=circularity)
