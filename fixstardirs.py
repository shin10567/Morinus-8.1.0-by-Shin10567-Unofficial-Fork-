# -*- coding: utf-8 -*-
import math
import datetime
import sweastrology as swe
import os
import houses
import common  # Morinus의 ephe 경로 사용 (common.common.ephepath)
import chart
import fixstars
import primdirs
import astrology 
import common  # Morinus의 ephe 경로 사용 (common.common.ephepath)
#try: swe.set_ephe_path(common.common.ephepath)
#except: pass
def _ensure_swisseph_path():
    # 1) Morinus 설정에서 우선 시도
    cands = []
    try:
        ep = getattr(common.common, 'ephepath', '')
        if ep:
            ep = os.path.expandvars(os.path.expanduser(ep))
            if not os.path.isabs(ep):
                # 모듈 파일 위치 기준으로 절대경로 변환
                base = os.path.abspath(os.path.dirname(__file__))
                ep_abs = os.path.normpath(os.path.join(base, ep))
                cands += [ep_abs]
            cands += [ep, os.path.join(ep, 'SWEP', 'Ephem')]
    except Exception:
        pass
    # 2) 모듈 기준 상대 경로들
    here = os.path.abspath(os.path.dirname(__file__))
    cands += [
        os.path.join(here, 'SWEP', 'Ephem'),
        os.path.join(here, 'Ephem'),
        here,
        os.environ.get('SWEPH_PATH', '')  # 환경변수 지원
    ]
    # 3) 실제 Swiss Ephemeris 바이너리(se*.se1)가 있는 첫 경로로 설정
    for p in cands:
        if not p:
            continue
        p = os.path.normpath(p)
        try:
            if os.path.isdir(p) and any(fn.lower().startswith(('sepl_', 'sef', 'semo', 'sea'))
                                        for fn in os.listdir(p)):
                swe.swe_set_ephe_path(p)
                return
        except Exception:
            continue
    # 여기까지 못 잡았으면 그대로 두되, 이후 호출부에서 다시 시도/에러 노출
    # (raise로 끊고 싶으면 RuntimeError(...)를 던지도록 바꿔도 됨)

# 최초 1회 시도(실패해도 지나가게)
try:
    _ensure_swisseph_path()
except Exception:
    pass

# import re

NAIBOD_COEFF = primdirs.PrimDirs.staticData[primdirs.PrimDirs.NAIBOD][3]  # 1.01456164
# [ADD] ---- Primary Directions Key를 따르는 arc→years 변환 헬퍼 ----
DEG = math.pi / 180.0
TROPICAL_YEAR = 365.2421897

def _norm360(x):
    return x % 360.0

def _sun_coord_deg(jd_ut, equatorial=False):
    _ensure_swisseph_path()
    """equatorial=True면 적경(°), False면 황경(°) 반환"""
    flags = astrology.SEFLG_SWIEPH | (astrology.SEFLG_EQUATORIAL if equatorial else 0)
    try:
        vals, _ = swe.swe_calc_ut(jd_ut, astrology.SE_SUN, flags)
    except Exception:
        # 파일(ephe) 없으면 내부 알고리즘(MOSEPH)로 재시도 → 파일 불필요
        flags = astrology.SEFLG_MOSEPH | (astrology.SEFLG_EQUATORIAL if equatorial else 0)
        vals, _ = swe.swe_calc_ut(jd_ut, astrology.SE_SUN, flags)
    lon = vals[0]
    return _norm360(lon)


def _true_solar_arc_years(horoscope, options, arc_deg, direct):
    """진태양(적경/황경) 동적키: 출생 시점에서 태양 좌표가 arc_deg만큼 변하는 시점까지의 '연수' 반환"""
    equ  = (options.pdkeyd == primdirs.PrimDirs.TRUESOLAREQUATORIALARC)
    jd0  = _birth_jd_ut(horoscope)
    base = _sun_coord_deg(jd0, equ)
    # Direct이거나(+) / Converse에서도 'Use regressive'가 꺼져 있으면(+) 정방으로, 그렇지 않으면 역방(-)
    sign = +1.0 if (direct or not getattr(options, 'useregressive', False)) else -1.0

    # 하루 이동량으로 초기 추정: 적경/황경 각각에 대해 실제 하루차로 계측
    if sign > 0:
        step = _norm360(_sun_coord_deg(jd0 + 1.0, equ) - base)
    else:
        step = _norm360(base - _sun_coord_deg(jd0 - 1.0, equ))
    if step < 1e-6:
        step = 0.985647  # 안전한 기본치(황경 기준 하루 이동량)
    # wrap-around로 2° 근처가 잡히는 드문 케이스 보정(태양은 ~1°/day가 정상)
    if step > 2.0:
        step = 360.0 - step

    t0 = 0.0
    t1 = sign * (arc_deg / step)  # days
    MAX_DAYS = 400.0  # 1년(≈365d)보다 약간 큰 안전 범위
    if abs(t1) > MAX_DAYS:
        t1 = math.copysign(MAX_DAYS, t1)

    def f(t):
        pos = _sun_coord_deg(jd0 + t, equ)
        if sign > 0:
            return _norm360(pos - base) - arc_deg
        else:
            return _norm360(base - pos) - arc_deg

    f0 = f(t0)
    f1 = f(t1)
    for _ in range(8):
        denom = (f1 - f0)
        if abs(denom) < 1e-12:
            # 기울기 소실 → 폭주 방지: 이분법성 수렴으로 전환
            t2 = 0.5 * (t1 + t0)
        else:
            t2 = t1 - f1 * (t1 - t0) / denom

        # 비정상 추정치(무한/NaN/범위초과) 클램프
        if not math.isfinite(t2) or abs(t2) > MAX_DAYS:
            t2 = 0.5 * (t1 + t0)

        t0, f0, t1, f1 = t1, f1, t2, f(t2)
        if abs(t1 - t0) < 1e-6 or abs(f1) < 1e-9:
            break
    return abs(t1)  

def _birthday_solar_arc_years(horoscope, options, arc_deg):
    """생일태양(적경/황경) 동적키: 출생일과 다음날 태양 이동량으로 환산"""
    equ = (options.pdkeyd == primdirs.PrimDirs.BIRTHDAYSOLAREQUATORIALARC)
    jd0 = _birth_jd_ut(horoscope)
    c0 = _sun_coord_deg(jd0, equ)
    c1 = _sun_coord_deg(jd0 + 1.0, equ)
    d = _norm360(c1 - c0)
    return (arc_deg / d) if d != 0.0 else 0.0

def _arc_to_years_from_primary_key(horoscope, options, arc_deg, direct):
    """PrimDirs의 calcTime 로직을 최소 구현(정적키/동적키 모두 지원)"""
    if options.pdkeydyn:
        # 동적 키
        if options.pdkeyd in (primdirs.PrimDirs.TRUESOLAREQUATORIALARC,
                              primdirs.PrimDirs.TRUESOLARECLIPTICALARC):
            return _true_solar_arc_years(horoscope, options, arc_deg, direct)
        else:
            return _birthday_solar_arc_years(horoscope, options, arc_deg)
    else:
        # 정적 키
        if options.pdkeys == primdirs.PrimDirs.CUSTOMER:
            val = (options.pdkeydeg + options.pdkeymin/60.0 + options.pdkeysec/3600.0)  # deg/year
            return (arc_deg / val) if val != 0.0 else 0.0
        else:
            coeff = primdirs.PrimDirs.staticData[options.pdkeys][primdirs.PrimDirs.COEFF]  # years/deg
            return arc_deg * coeff
# [END ADD]

_FIXSTAR_CAT_DB = None
def _adlat(phi_deg, dec_deg):
    """ADlat = asin(tan φ * tan δ). |tanφ·tanδ| > 1 → ASC/DSC 부재."""
    val = math.tan(math.radians(phi_deg)) * math.tan(math.radians(dec_deg))
    if abs(val) > 1.0:
        return None
    return math.degrees(math.asin(val))

def _ramc_pack(horoscope):
    """RAMC, RAIC, AOASC, DODESC (모리누스와 동일 정의)"""
    try:
        ramc = horoscope.houses.ascmc2[houses.Houses.MC][houses.Houses.RA]
    except Exception:
        ramc = _get_ramc0_deg(horoscope)
    raic   = (ramc + 180.0) % 360.0
    aoasc  = (ramc +  90.0) % 360.0
    dodesc = (ramc + 270.0) % 360.0
    return ramc, raic, aoasc, dodesc

def _arc_direct(base_deg, target_deg):
    """직행(D): base→target 으로 전진해야 하는 양(0..360)"""
    return (target_deg - base_deg) % 360.0

def _arc_converse(base_deg, target_deg):
    """역행(C): base←target 으로 후진해야 하는 양(0..360)"""
    return (base_deg - target_deg) % 360.0

def _fixstars_cat_paths():
    # 네가 말한 경로: 작업폴더\SWEP\Ephem 도 같이 스캔
    import os
    paths = []
    try:
        ep = getattr(common.common, 'ephepath', '')
        if ep:
            paths += [
                os.path.join(ep, 'sefstars.txt'),
                os.path.join(ep, 'SWEP', 'Ephem', 'sefstars.txt'),
                os.path.join(ep, 'fixstars.cat'),
                os.path.join(ep, 'fixedstars.cat'),
                os.path.join(ep, 'SWEP', 'Ephem', 'fixstars.cat'),
            ]
    except Exception:
        pass
    here = os.path.dirname(__file__)
    paths += [
        os.path.join(here, 'SWEP', 'Ephem', 'sefstars.txt'),
        os.path.join(here, 'sefstars.txt'),
        os.path.join(here, 'SWEP', 'Ephem', 'fixstars.cat'),
        os.path.join(here, 'fixstars.cat'),
        os.path.join(here, 'fixedstars.cat'),
    ]
    # 존재하는 것만
    return [p for p in paths if os.path.isfile(p)]

def _load_fixstars_cat():
    """
    fixstars/fixedstars.cat을 1회 캐시 로드:
      code -> {name, ra_j2000_deg, dec_j2000_deg, pm_ra_sec, pm_dec_arcsec}
    (콤마 구분 포맷 기준. 없으면 0으로 간주)
    """
    global _FIXSTAR_CAT_DB
    if _FIXSTAR_CAT_DB is not None:
        return _FIXSTAR_CAT_DB

    db = {}
    for path in _fixstars_cat_paths():
        try:
            f = open(path, 'r')
            for line in f:
                s = line.strip()
                if not s or s.startswith('#'):
                    continue
                parts = [p.strip() for p in s.split(',')]
                if len(parts) < 9:
                    continue
                name = parts[0]
                code = parts[1].lstrip(',')
                # RA
                try:
                    ra_h = float(parts[3]); ra_m = float(parts[4]); ra_s = float(parts[5])
                    ra_deg = (ra_h + ra_m/60.0 + ra_s/3600.0) * 15.0
                except:
                    continue
                # Dec
                try:
                    dec_d_raw = parts[6]
                    dec_d = abs(float(dec_d_raw))
                    dec_m = float(parts[7]); dec_s = float(parts[8])
                    sign = -1.0 if str(dec_d_raw).strip().startswith('-') else 1.0
                    dec_deg = sign * (dec_d + dec_m/60.0 + dec_s/3600.0)
                except:
                    continue
                pm_ra_sec = 0.0
                pm_dec_arcsec = 0.0
                try:
                    # 파일별 단위 판별: sefstars.txt( mas/yr, RA에 cosδ 포함 ) vs legacy( 초/세기, 호초/세기 )
                    is_sef = os.path.basename(path).lower().startswith('sefstars')
                    if is_sef:
                        # parts[9]=pmRA(mas/yr * cosδ0), parts[10]=pmDE(mas/yr)
                        pm_ra_masy = float(parts[9]) if len(parts) >= 10 else 0.0
                        pm_de_masy = float(parts[10]) if len(parts) >= 11 else 0.0
                        # 내부 형식으로 변환:
                        #   RA:  (mas/yr * cosδ0) → 초(시간)/세기 = ( (mas/yr)/cosδ0 ) / 150
                        #   Dec:  mas/yr → 호초/세기 = (mas/yr) / 10
                        cosd = max(1e-12, math.cos(math.radians(dec_deg)))
                        pm_ra_sec     = (pm_ra_masy / cosd) / 150.0
                        pm_dec_arcsec = pm_de_masy / 10.0
                    elif len(parts) >= 11:
                        pm_ra_sec     = float(parts[9])
                        pm_dec_arcsec = float(parts[10])
                except:
                    pm_ra_sec = 0.0; pm_dec_arcsec = 0.0
                db[code] = {
                    'name': name,
                    'ra_j2000_deg': ra_deg,
                    'dec_j2000_deg': dec_deg,
                    'pm_ra_sec': pm_ra_sec,
                    'pm_dec_arcsec': pm_dec_arcsec
                }
            f.close()
        except Exception:
            continue

    _FIXSTAR_CAT_DB = db
    return _FIXSTAR_CAT_DB

# --- Python 2/3 unicode helpers ---
try:
    unicode  # Py2
except NameError:
    unicode = str
    basestring = (str, )
# --- fixed stars catalog path helper (supports both names) ---
def _fixstars_cat_path():
    base = getattr(common.common, 'ephepath', '')
    p0 = os.path.join(base, 'sefstars.txt')
    p1 = os.path.join(base, 'SWEP', 'Ephem', 'sefstars.txt')
    p2 = os.path.join(base, 'fixstars.cat')     # legacy
    p3 = os.path.join(base, 'SWEP', 'Ephem', 'fixstars.cat')   # legacy in SWEP\Ephem
    p4 = os.path.join(base, 'fixedstars.cat')   # legacy alt
    if os.path.exists(p0): return p0       # 1) ep\sefstars.txt
    if os.path.exists(p1): return p1       # 2) ep\SWEP\Ephem\sefstars.txt
    if os.path.exists(p2): return p2       # 3) legacy
    if os.path.exists(p3): return p3       # 4) legacy in SWEP\Ephem
    if os.path.exists(p4): return p4       # 5) legacy alt
    return None

def _cat_all_names_in_order():
    """
    카탈로그의 '첫 컬럼 이름'을 위에서 아래로 그대로 읽어 반환.
    콤마/세미콜론/공백 포맷 모두 지원.
    """
    path = _fixstars_cat_path()
    if not path:
        return []
    names = []
    f = open(path, "r")
    try:
        for ln in f:
            if not isinstance(ln, unicode):
                try: ln = ln.decode('utf-8', 'ignore')
                except: pass
            s = ln.strip()
            if (not s) or s.startswith("#"):
                continue
            if "," in s:
                nm = s.split(",", 1)[0].strip()
            elif ";" in s:
                nm = s.split(";", 1)[0].strip()
            else:
                nm = s.split()[0].strip()
            if nm:
                names.append(nm if isinstance(nm, unicode) else unicode(nm))
    finally:
        try: f.close()
        except: pass
    return names

def _ra_dec_star_ofdate_from_code(code, jd_ut):
    """
    Swiss Ephemeris가 해당 UT에 대해 계산한
    of-date 적경/적위(deg)를 반환한다.
    """
    _ensure_swisseph_path()

    q = code if code.startswith(u',') else (u',' + code)
    flags = (
        astrology.SEFLG_SWIEPH |
        astrology.SEFLG_EQUATORIAL
    )

    ret, name, dat, serr = swe.swe_fixstar_ut(
        q,
        jd_ut,
        flags
    )

    # Morinus의 sweastrology.pyd는 ret과 serr를
    # 각각 1원소 튜플로 반환한다.
    retflag = (
        ret[0]
        if isinstance(ret, (list, tuple)) and ret
        else ret
    )
    errmsg = (
        serr[0]
        if isinstance(serr, (list, tuple)) and serr
        else serr
    )

    try:
        failed = retflag < 0
    except (TypeError, ValueError):
        failed = False

    if failed or dat is None or len(dat) < 2:
        raise RuntimeError(
            errmsg or (
                u"Swiss Ephemeris fixed-star calculation failed: %s" %
                code
            )
        )

    try:
        rawname = (
            name[0]
            if isinstance(name, (list, tuple))
            else name
        )

        if isinstance(rawname, bytes):
            rawname = rawname.decode(
                'utf-8',
                'replace'
            )

        dispname = rawname.split(u',')[0].strip()

    except Exception:
        dispname = code.lstrip(',')

    return dat[0] % 360.0, dat[1], dispname
    
def _clamp(x, a, b): 
    return a if x < a else b if x > b else x

def _norm360(x):
    x = x % 360.0
    return x if x >= 0 else x + 360.0

def asc_dsc_exists(phi_deg, dec_deg):
    # |tan φ * tan δ| <= 1 이어야 상승/하강 존재
    x = abs(math.tan(phi_deg*DEG) * math.tan(dec_deg*DEG))
    return x <= 1.0 - 1e-12  # 임계 근접 수치 폭주 방지 마진

def _pair_arc_and_label(diff_deg):
    """
    primdirs.create()와 같은 규칙:
      - 작은호(≤180)를 기본으로 취하고, 그때의 레이블이 D(직행)
      - 보완호(360-작은호)는 C(역행)
      - diff가 180초과면 레이블을 뒤집는 효과가 발생
    """
    d = diff_deg % 360.0
    if d <= 180.0:
        return (d, 'D'), (360.0 - d, 'C')
    else:
        # 작은호는 360-d (역행이 더 가깝다)
        return (360.0 - d, 'C'), (d, 'D')

def primary_arcs(ramc0_deg, ramc_evt_deg):
    # Direct/Converse 모두 "미래 나이"로 매핑
    arc_dir  = _norm360(ramc_evt_deg - ramc0_deg)
    arc_conv = _norm360(ramc0_deg - ramc_evt_deg)
    return arc_dir, arc_conv

def arc_to_age_years_naibod(arc_deg):
    return arc_deg / 360.0

def _get_ramc0_deg(horoscope):
    # 1) 이미 계산된 RAMC 보유 시 재사용
    for cand in ("ramc", "RAMC", "ramc_deg", "ramc0"):
        if hasattr(horoscope, cand):
            val = getattr(horoscope, cand)
            try:
                return float(val) % 360.0
            except:
                pass
    # 2) Fallback: LST(그리니치 항성시 + 경도)로 계산
    jd_ut = float(getattr(horoscope, "jd_ut", getattr(horoscope, "jdut", 0.0)))
    lon_deg = float(getattr(horoscope, "lon", getattr(horoscope, "longitude", 0.0)))
    sid_hours = swe.swe_sidtime(jd_ut)  # Greenwich sidereal time [hours]
    lst_deg = (sid_hours * 15.0 + lon_deg) % 360.0
    return lst_deg

def _birth_jd_ut(horoscope):
    try:
        return float(horoscope.time.jd)
    except:
        return float(getattr(horoscope, "jd_ut", getattr(horoscope, "jdut", 0.0)))

def _observer_lat(horoscope):
    try:
        return float(horoscope.place.lat)
    except:
        pass
    try:
        deglat = float(horoscope.place.deglat)
        minlat = float(getattr(horoscope.place, 'minlat', 0.0))
        seclat = float(getattr(horoscope.place, 'seclat', 0.0))
        north  = bool(getattr(horoscope.place, 'north', True))
        lat = abs(deglat) + minlat/60.0 + seclat/3600.0
        if not north:
            lat = -lat
        return lat
    except:
        return float(getattr(horoscope, "lat", getattr(horoscope, "latitude", 0.0)))
def _calendar_flag(chrt, options):
    # 1=Gregorian, 0=Julian
    try:
        calobj = getattr(chrt, "time", None)
        if calobj is not None:
            return 0 if calobj.cal == chart.Time.JULIAN else 1
    except Exception:
        pass
    cal = getattr(options, "calendar", "greg")
    if isinstance(cal, int):
        return 1 if cal != 0 else 0
    cal = str(cal).lower()
    return 1 if ("greg" in cal or cal == "g") else 0
def _cat_name_to_code_map():
    """카탈로그 DB에서 name→code 매핑 생성."""
    db = _load_fixstars_cat()
    m = {}
    for code, rec in db.items():
        nm = rec.get('name', u'')
        if not isinstance(nm, unicode):
            try: nm = unicode(nm)
            except: pass
        m[nm] = code
    return m

def _selected_star_codes(options):
    """
    우선순위:
      1) options.fixstars 가 dict이면 그 'key(코드)'만 사용
      2) options.pdfixstarssel 이 dict이면 True인 '이름'을 code로 매핑해 사용
      (둘 다 없으면 빈 리스트)
    반환: ['alTau', 'spica', ...] 처럼 카탈로그 'code' 리스트
    """
    # 1) fixstars: {code: ...}
    fs = getattr(options, 'fixstars', None)
    if isinstance(fs, dict) and len(fs) > 0:
        try:
            keys_iter = fs.iterkeys()
        except AttributeError:
            keys_iter = fs.keys()
        out = []
        for k in keys_iter:
            ku = k if isinstance(k, unicode) else unicode(k)
            ku = ku.strip().lstrip(',')  # 혹시 앞에 콤마가 붙어 있다면 제거
            if ku:
                out.append(ku)
        if out:
            return out

    # 2) pdfixstarssel: {display name: True/False}
    selmap = getattr(options, 'pdfixstarssel', None)
    if isinstance(selmap, dict) and len(selmap) > 0:
        name2code = _cat_name_to_code_map()
        out = []
        for nm, flag in selmap.items():
            if not flag:
                continue
            nmu = nm if isinstance(nm, unicode) else unicode(nm)
            code = name2code.get(nmu)
            if code:
                out.append(code)
        if out:
            return out

    # 3) 아무 것도 못 찾음
    return []

def _options_selected_stars(options):
    """
    사용자가 켠 항성만 반환.
    반환값: ['alTau', 'alLeo', ...]  # fixstars.cat의 'code' 필드 (콤마 없이)
    (paranwnd.py와 동일한 방식: options.fixstars 딕셔너리의 key만 사용)
    """
    try:
        fs = getattr(options, 'fixstars', {})
    except Exception:
        return []
    # Py2/3 호환 키 이터레이터
    try:
        keys_iter = fs.iterkeys()
    except AttributeError:
        keys_iter = fs.keys()

    out = []
    for k in keys_iter:
        # unicode 보정
        try:
            ku = k if isinstance(k, unicode) else unicode(k)
        except NameError:
            ku = k
        out.append(ku.strip())
    return out

    # 2-2) 딕셔너리 {이름: bool}
    if isinstance(cand, dict):
        return [ (k if isinstance(k, unicode) else unicode(k)) for k, v in cand.items() if bool(v) ]

    # 2-3) 리스트/튜플: (이름,) 또는 (이름, bool) 또는 그냥 이름 문자열
    if isinstance(cand, (list, tuple)):
        out = []
        for it in cand:
            if isinstance(it, (list, tuple)) and len(it) >= 1:
                nm = it[0]
                flag = True if len(it) == 1 else bool(it[1])
                if flag:
                    out.append(nm if isinstance(nm, unicode) else unicode(nm))
            elif isinstance(it, basestring):
                out.append(it if isinstance(it, unicode) else unicode(it))
        return out

    # 2-4) 없거나 인식 실패 → 빈 목록
    return []

    # 3-2) 딕셔너리 {이름: bool}
    if isinstance(cand, dict):
        out = [ (k if isinstance(k, unicode) else unicode(k)) for k,v in cand.items() if v ]
        return out

    # 3-3) 리스트/튜플: (이름,) 또는 (이름, bool) 또는 그냥 이름 문자열들
    if isinstance(cand, (list, tuple)):
        out = []
        for it in cand:
            if isinstance(it, (list, tuple)) and len(it) >= 1:
                nm = it[0]
                flag = True if len(it) == 1 else bool(it[1])
                if flag:
                    out.append(nm if isinstance(nm, unicode) else unicode(nm))
            elif isinstance(it, basestring):
                out.append(it if isinstance(it, unicode) else unicode(it))
        return out

    # 그 외는 지원 안 함 → 빈 목록
    return []

def _fallback_names_from_cat(path=None):
    """
    선택 리스트를 못 얻었을 때 최후의 안전장치.
    Morinus의 ephe 경로에 있는 fixedstars.cat에서 '이름'만 긁어온다.
    라인 포맷이 버전별로 다르므로 세미콜론/탭/다중 공백을 모두 시도.
    """
    if path is None:
        path = _fixstars_cat_path()
    if not path:
        return []

    names = []
    try:
        with open(path, "r") as f:
            for ln in f:
                ln = ln.strip()
                if not ln or ln.startswith("#"):
                    continue
                if ";" in ln:
                    parts = [x.strip() for x in ln.split(";")]
                    nm = parts[0]
                elif "\t" in ln:
                    nm = ln.split("\t", 1)[0].strip()
                else:
                    # 연속 공백 분리
                    toks = ln.split()
                    nm = toks[0]
                if nm:
                    names.append(unicode(nm) if not isinstance(nm, unicode) else nm)
    except Exception:
        pass
    return names

def _date_string_from_jd(jd_ut, chrt, options):
    gregflag = _calendar_flag(chrt, options)  # 1=Greg, 0=Jul
    y, m, d, frac = swe.swe_revjul(jd_ut, gregflag)  # UTC 기준
    hh = int(frac * 24.0)
    mm = int((frac * 24.0 - hh) * 60.0)
    return u"{0:04d}-{1:02d}-{2:02d} {3:02d}:{4:02d} UTC".format(y, m, d, hh, mm)

def compute_fixedstar_angle_rows(horoscope, options, age_range=None, direction=None):
    rows = []

    # 0) 기본 상수
    NAIBOD_DEG_PER_DAY = 360.0 / 365.2421897

    # 1) 출생 RAMC/위도
    ramc0 = _get_ramc0_deg(horoscope)        # 기존 함수 그대로 사용
    phi   = _observer_lat(horoscope)         # 위도 얻기 (이미 정의돼 있음)
    jd0   = getattr(getattr(horoscope, 'time', None), 'jd', None)
    if jd0 is None:
        return []
    if age_range is None:
        age_range = (0.0, primdirs.PrimDirs.LIMIT)
    if direction is None:
        direction = primdirs.PrimDirs.BOTHDC
    lo_age, hi_age = age_range

    # 2) 사용자가 켠 항성 '코드'만 모으기
    codes = _selected_star_codes(options)
    if not codes:
        return []

    # 표시용 이름 가져오기 위해 DB 미리 로드
    _db_cache = _load_fixstars_cat()
    # 3) 각 항성(코드)에 대해 네 각도 계산 → 150년 확장
    max_days = hi_age * 365.2421897
    for code in codes:
        # of-date RA/Dec 계산(세차+고유운동 반영)
        try:
            ra, dec, dispname = _ra_dec_star_ofdate_from_code(code, jd0)
        except Exception:
            continue
        # 표시용 이름이 DB에 있으면 그걸로 덮어쓰기
        try:
            dispname = _db_cache.get(code, {}).get('name', dispname)
        except Exception:
            pass
        if not isinstance(dispname, unicode):
            try: dispname = unicode(dispname)
            except: pass
        # 옵션이 비어있으면 JSON에서 복구
        if (not hasattr(options, 'fixstarAliasMap')) or (not isinstance(options.fixstarAliasMap, dict)) or (not options.fixstarAliasMap):
            import common, os, json
            alias_json = os.path.join(common.common.ephepath, 'fixstar_aliases.json')
            if os.path.isfile(alias_json):
                with open(alias_json, 'r') as _f:
                    _data = json.load(_f)
                if isinstance(_data, dict):
                    options.fixstarAliasMap = dict(_data)

        # [ADD] FixStarsDlg에서 사용자가 고른 표기(코드→표시명 맵)가 있으면 그것을 우선
        try:
            if hasattr(options, 'fixstarAliasMap') and code in options.fixstarAliasMap:
                dispname = options.fixstarAliasMap[code]
        except Exception:
            pass

        # 출생 RAMC 세트 (MC, IC, AOASC, DODESC)
        ramc, raic, aoasc, dodesc = _ramc_pack(horoscope)

        # ADlat로 ASC/DSC 가능성 판단
        ad = _adlat(phi, dec)
        # 선택된 프라이머리 디렉션 방식 (UTP는 항성-앵글에선 배제 → Placidian(Semiarc)로 취급)
        pd_method = getattr(options, 'primarydir', primdirs.PrimDirs.PLACIDIANSEMIARC)
        if pd_method == primdirs.PrimDirs.PLACIDIANUNDERTHEPOLE:
            pd_method = primdirs.PrimDirs.PLACIDIANSEMIARC

        # 각도쌍: (표시각, target, base)
        # ==> 프라이머리의 옵션(Options.sigangles: [Asc, Dsc, MC, IC])을 그대로 적용
        sigflags = getattr(options, 'sigangles', [True, True, True, True])
        want = set()
        try:
            # PD와 동일 인덱스: [Asc, Dsc, MC, IC] = [0,1,2,3]
            if sigflags[2]: want.add("MC")
            if sigflags[3]: want.add("IC")
            if sigflags[0]: want.add("ASC")
            if sigflags[1]: want.add("DSC")
        except Exception:
            # 안전망: 모두 표시
            want = {"MC", "IC", "ASC", "DSC"}

        pairs = []
        # MC/IC는 언제나 정의됨
        if "MC" in want:
            pairs.append(("MC",  ra, ramc))
        if "IC" in want:
            pairs.append(("IC",  ra, raic))

        # ASC/DSC는 ADlat이 정의될 때만 가능
        if ad is not None:
            aostar = (ra - ad) % 360.0
            dostar = (ra + ad) % 360.0
            if "ASC" in want:
                pairs.append(("ASC", aostar, aoasc))
            if "DSC" in want:
                pairs.append(("DSC", dostar, dodesc))

        # 정방/역방 각각 1개씩만 생성 (k회전 확장 금지)
        for sig, target, base in pairs:
            arcD = _arc_direct(base, target)    # 0..360
            arcC = _arc_converse(base, target)  # 0..360

            # 이 두 줄을 아래 두 줄로 교체
            yrsD = _arc_to_years_from_primary_key(horoscope, options, arcD, True)
            yrsC = _arc_to_years_from_primary_key(horoscope, options, arcC, False)

            # 선택한 방향/나이 범위에 맞춰 D/C 개별 추가
            if direction in (primdirs.PrimDirs.BOTHDC, primdirs.PrimDirs.DIRECT):
                if lo_age <= yrsD <= hi_age:
                    jd_evt = jd0 + yrsD * 365.2421897
                    rows.append({
                        'prom': dispname,
                        'dc'  : 'D',
                        'sig' : sig,
                        'arc' : arcD,
                        'jd'  : jd_evt,
                    })

            if direction in (primdirs.PrimDirs.BOTHDC, primdirs.PrimDirs.CONVERSE):
                if lo_age <= yrsC <= hi_age:
                    jd_evt = jd0 + yrsC * 365.2421897
                    rows.append({
                        'prom': dispname,
                        'dc'  : 'C',
                        'sig' : sig,
                        'arc' : arcC,
                        'jd'  : jd_evt,
                    })

    # 4) 날짜 오름차순 정렬 후 문자열화
    rows.sort(key=lambda r: r['jd'])
    for r in rows:
        r['date'] = _date_string_from_jd(r['jd'], horoscope, options)

    return rows
