class SensorBins:
    """센서 값을 구간으로 바꾸고 구간이 바뀔 때만 이벤트를 낸다. 경계에서 떨리지 않게 여유를 둔다."""

    def __init__(self, th):
        self.th, self.hot, self.humid, self.dark = th, False, False, None
        self.values, self.last_shake = {}, float("-inf")

    def update(self, temp, hum, light, shake, now):
        th, events = self.th, []
        was_hot, was_dark = self.hot, self.dark
        if temp is not None:
            self.hot = temp >= th["hot"] - (th["hysteresis"] if self.hot else 0)
        if hum is not None:
            humid = hum >= th["humid"] - (th["hysteresis"] if self.humid else 0)
            if humid and not self.humid:
                events.append("humid")
            self.humid = humid
        self.dark = light < th["dark"] + (th["dark_hysteresis"] if self.dark else 0)
        if self.hot != was_hot:
            events.append("hot" if self.hot else "cool")
        # 켜자마자 밝다고 깨우지 않도록 첫 값은 기준으로만 쓴다.
        if was_dark is not None and self.dark != was_dark:
            events.append("dark" if self.dark else "light")
        if shake and now - self.last_shake >= th["shake_cooldown_s"]:
            self.last_shake = now
            events.append("shake")
        self.values = {"temp": temp, "hum": hum, "light": light,
                       "hot": self.hot, "humid": self.humid, "dark": self.dark}
        return events
