# -*- coding: utf-8 -*-
import astrology
import util
import math
#from paranwnd import _sunrise_sunset_for_local_day_geometric as sunrise_sunset_ut
#from paranwnd import _sunrise_span_for_local_day           as sunrise_span_ut

class PlanetaryHours:
    #From sunrise!! (till next sunrise)
    #Monday: Moon, Saturnus, Jupiter, Mars, Sun, Venus, Mercury, Moon...
    #Sunday: Sun, Venus, Mercury, Moon, Saturnus, Jupiter, Mars, Sun...
    PHs = ((1, 6, 5, 4, 0, 3, 2, 1, 6, 5, 4, 0, 3, 2, 1, 6, 5, 4, 0, 3, 2, 1, 6, 5),
            (4, 0, 3, 2, 1, 6, 5, 4, 0, 3, 2, 1, 6, 5, 4, 0, 3, 2, 1, 6, 5, 4, 0, 3),
            (2, 1, 6, 5, 4, 0, 3, 2, 1, 6, 5, 4, 0, 3, 2, 1, 6, 5, 4, 0, 3, 2, 1, 6),
            (5, 4, 0, 3, 2, 1, 6, 5, 4, 0, 3, 2, 1, 6, 5, 4, 0, 3, 2, 1, 6, 5, 4, 0),
            (3, 2, 1, 6, 5, 4, 0, 3, 2, 1, 6, 5, 4, 0, 3, 2, 1, 6, 5, 4, 0, 3, 2, 1),
            (6, 5, 4, 0, 3, 2, 1, 6, 5, 4, 0, 3, 2, 1, 6, 5, 4, 0, 3, 2, 1, 6, 5, 4),
            (0, 3, 2, 1, 6, 5, 4, 0, 3, 2, 1, 6, 5, 4, 0, 3, 2, 1, 6, 5, 4, 0, 3, 2))


    def __init__(self, lon, lat, altitude, weekday, jd, tz_hours):
        offs = float(tz_hours) / 24.0
        self.risetime = None
        self.settime = None
        self.hrlen = None
        self.daytime = None
        self.weekday = weekday

        # 태양 중심이 기하학적 지평선(h=0°)에 닿는 순간을
        # 주간/야간과 시주의 단일 경계로 사용한다.
        # 굴절과 태양 반지름은 모두 배제한다.
        event_flags = (
            astrology.SE_BIT_DISC_CENTER |
            astrology.SE_BIT_NO_REFRACTION
        )

        def _event_after(day_start_ut, event_type):
            ret, event_ut, serr = astrology.swe_rise_trans(
                day_start_ut,
                astrology.SE_SUN,
                '',
                astrology.SEFLG_SWIEPH,
                event_type | event_flags,
                lon,
                lat,
                float(altitude),
                0.0,
                0.0
            )

            if ret < 0:
                raise RuntimeError(
                    serr or 'Sunrise/sunset calculation failed'
                )

            return event_ut

        # 현재 UT가 속한 현지 달력일의 자정을 구한다.
        local_jd = jd + offs
        year, month, day, local_hour = astrology.swe_revjul(
            local_jd,
            astrology.SE_GREG_CAL
        )
        local_midnight = astrology.swe_julday(
            year,
            month,
            day,
            0.0,
            astrology.SE_GREG_CAL
        )
        day_start_ut = local_midnight - offs

        rise_today = _event_after(
            day_start_ut,
            astrology.SE_CALC_RISE
        )
        set_today = _event_after(
            day_start_ut,
            astrology.SE_CALC_SET
        )

        HOURSPERHALFDAY = 12.0

        # 일출 순간은 주간에 포함하고,
        # 일몰 순간부터는 야간으로 전환한다.
        if rise_today <= jd < set_today:
            self.daytime = True
            self.risetime = rise_today + offs
            self.settime = set_today + offs

            self.hrlen = (
                self.settime - self.risetime
            ) / HOURSPERHALFDAY

            hr = int(
                (local_jd - self.risetime) / self.hrlen
            )

        else:
            self.daytime = False

            # 현지 자정 이후부터 일출 전까지:
            # 전날 일몰부터 오늘 일출까지의 야간이다.
            if jd < rise_today:
                set_prev = _event_after(
                    day_start_ut - 1.0,
                    astrology.SE_CALC_SET
                )

                self.settime = set_prev + offs
                self.risetime = rise_today + offs
                self.weekday = util.getPrevDay(self.weekday)

            # 오늘 일몰 이후:
            # 오늘 일몰부터 다음 날 일출까지의 야간이다.
            else:
                rise_next = _event_after(
                    day_start_ut + 1.0,
                    astrology.SE_CALC_RISE
                )

                self.settime = set_today + offs
                self.risetime = rise_next + offs

            self.hrlen = (
                self.risetime - self.settime
            ) / HOURSPERHALFDAY

            hr = 12 + int(
                (local_jd - self.settime) / self.hrlen
            )

        # 지평선 및 시주 경계의 극미한 부동소수점 오차 방지
        hr = max(0, min(23, hr))

        self.planetaryhour = PlanetaryHours.PHs[
            self.weekday
        ][hr]
        
    def revTime(self, tjd):
        jy, jm, jd, jh = astrology.swe_revjul(tjd, 1)
        d, m, s = util.decToDeg(jh)
        return (d, m, s)

        
    def logCalc(self, tjd):
        #in GMT!
        jy, jm, jd, jh = astrology.swe_revjul(tjd, 1)
        d, m, s = util.decToDeg(jh)
        print ('GMT: %d.%d.%d %d:%d:%d' % (jy,jm,jd, d, m, s))