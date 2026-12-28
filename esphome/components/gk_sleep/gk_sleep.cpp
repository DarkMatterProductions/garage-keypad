#include "gk_sleep.h"

#include <algorithm>
#include <cinttypes>
#include <cstdio>

#include "driver/gpio.h"
#include "driver/rtc_io.h"
#include "esp_rom_sys.h"
#include "esp_sleep.h"
#include "esphome/components/api/api_server.h"
#include "esphome/core/application.h"
#include "esphome/core/hal.h"
#include "esphome/core/log.h"

namespace esphome::gk_sleep {

static const char *const TAG = "gk_sleep";

// A woken keypad waits this long for the keypad component to report the key
// itself (it does when the finger is still down) before passing the key on.
static const uint32_t WAKE_KEY_GRACE_MS = 250;
// Never stay awake longer than this after the last key press, even when
// nothing has connected or the NFC chip looks busy.
static const uint32_t MAX_AWAKE_MS = 30000;
// How long after connecting to wait for the debug setting before saying it is missing
static const uint32_t DEBUG_STATE_WAIT_MS = 5000;
// How long after the first client to wait for Home Assistant itself before saying it is missing
static const uint32_t HA_CONNECT_WAIT_MS = 8000;
// Another client only keeps the keypad awake once it has stayed connected this long. The ESPHome
// dashboard checks devices with connections that last a fraction of a second.
static const uint32_t OTHER_CLIENT_MIN_MS = 3000;
static const uint32_t CHECK_EVERY_MS = 100;
// A key held down this long is stuck (dirt, moisture). Sleep on a timer
// instead, because a held key would wake the chip again at once.
static const uint32_t STUCK_KEY_MS = 60000;
static const uint64_t STUCK_KEY_SLEEP_US = 300ULL * 1000 * 1000;

static void configure_pin(uint8_t pin, gpio_mode_t mode, bool pull_up, bool pull_down) {
  gpio_config_t cfg = {};
  cfg.pin_bit_mask = 1ULL << pin;
  cfg.mode = mode;
  cfg.pull_up_en = pull_up ? GPIO_PULLUP_ENABLE : GPIO_PULLUP_DISABLE;
  cfg.pull_down_en = pull_down ? GPIO_PULLDOWN_ENABLE : GPIO_PULLDOWN_DISABLE;
  cfg.intr_type = GPIO_INTR_DISABLE;
  gpio_config(&cfg);
}

void GkSleep::setup() {
  this->last_activity_ = millis();
  if (!this->enabled_) {
    this->disable_loop();
    return;
  }
#ifdef USE_OTA_STATE_LISTENER
  ota::get_global_ota_callback()->add_global_state_listener(this);
#endif

  // The pins were held while asleep. Let go of them before anything else uses them.
  this->release_pins_();

  char note[120];
  const esp_sleep_wakeup_cause_t cause = deep_sleep::primary_wakeup_cause();
  if (cause == ESP_SLEEP_WAKEUP_EXT1) {
    std::string cols;
    const uint64_t status = esp_sleep_get_ext1_wakeup_status();
    for (size_t i = 0; i < this->columns_.size(); i++) {
      if (status & (1ULL << this->columns_[i]))
        cols += " " + std::to_string(i + 1);
    }
    snprintf(note, sizeof(note), "Woke by a key press in column%s, %" PRIu32 " ms after power-on", cols.c_str(),
             millis());
    this->boot_notes_.push_back(note);

    const int index = this->scan_for_key_();
    if (index >= 0 && static_cast<size_t>(index) < this->keys_.size()) {
      this->wake_key_ = static_cast<uint8_t>(this->keys_[index]);
      snprintf(note, sizeof(note), "Read the key that woke it: '%c' (row %d, column %d)", this->wake_key_,
               index / static_cast<int>(this->columns_.size()) + 1,
               index % static_cast<int>(this->columns_.size()) + 1);
    } else {
      snprintf(note, sizeof(note),
               "The key was released before it could be read, so it is not counted. The first digit is missing.");
    }
    this->boot_notes_.push_back(note);
  } else {
    const bool reset = cause == ESP_SLEEP_WAKEUP_UNDEFINED;
    snprintf(note, sizeof(note), "Started by %s, not by a key press", reset ? "power-on or a reset" : "the sleep timer");
    this->boot_notes_.push_back(note);
    // Opening the USB serial port resets the board. Stay awake so it can be updated or watched.
    this->service_session_ = reset && this->service_ms_ > 0;
  }
}

void GkSleep::release_pins_() {
  for (auto pin : this->rows_) {
    rtc_gpio_hold_dis(static_cast<gpio_num_t>(pin));
    rtc_gpio_deinit(static_cast<gpio_num_t>(pin));
  }
  for (auto pin : this->columns_) {
    rtc_gpio_hold_dis(static_cast<gpio_num_t>(pin));
    rtc_gpio_deinit(static_cast<gpio_num_t>(pin));
  }
}

// The keypad component keeps its rows as inputs and its columns pulled up.
void GkSleep::restore_keypad_pins_() {
  for (auto pin : this->rows_)
    configure_pin(pin, GPIO_MODE_INPUT, false, false);
  for (auto pin : this->columns_)
    configure_pin(pin, GPIO_MODE_INPUT, true, false);
}

// Drive one row high at a time with the columns pulled down. A pressed key
// joins the high row to its column. Returns the key's index, or -1 if no key
// (or more than one) is down.
int GkSleep::scan_for_key_() {
  const size_t cols = this->columns_.size();
  for (auto pin : this->rows_) {
    configure_pin(pin, GPIO_MODE_OUTPUT, false, false);
    gpio_set_level(static_cast<gpio_num_t>(pin), 0);
  }
  for (auto pin : this->columns_)
    configure_pin(pin, GPIO_MODE_INPUT, false, true);
  esp_rom_delay_us(50);

  int found = -1;
  int hits = 0;
  for (size_t r = 0; r < this->rows_.size(); r++) {
    const auto row = static_cast<gpio_num_t>(this->rows_[r]);
    gpio_set_level(row, 1);
    esp_rom_delay_us(30);
    for (size_t c = 0; c < cols; c++) {
      if (gpio_get_level(static_cast<gpio_num_t>(this->columns_[c]))) {
        if (found < 0)
          found = static_cast<int>(r * cols + c);
        hits++;
      }
    }
    gpio_set_level(row, 0);
  }
  this->restore_keypad_pins_();
  return hits == 1 ? found : -1;
}

bool GkSleep::key_is_down_() {
  for (auto pin : this->rows_) {
    configure_pin(pin, GPIO_MODE_OUTPUT, false, false);
    gpio_set_level(static_cast<gpio_num_t>(pin), 1);
  }
  for (auto pin : this->columns_)
    configure_pin(pin, GPIO_MODE_INPUT, false, true);
  esp_rom_delay_us(100);
  bool down = false;
  for (auto pin : this->columns_) {
    if (gpio_get_level(static_cast<gpio_num_t>(pin)))
      down = true;
  }
  this->restore_keypad_pins_();
  return down;
}

void GkSleep::note_key(uint8_t key) {
  this->last_activity_ = millis();
  if (this->wake_key_ != 0 && key == this->wake_key_)
    this->wake_key_seen_ = true;
}

void GkSleep::set_debug(bool debug) {
  this->debug_ = debug;
  if (debug)
    this->log_boot_();
}

void GkSleep::note_debug_state(bool debug) {
  this->debug_state_received_ = true;
  ESP_LOGI(TAG, "Debug mode is %s (from Home Assistant)", debug ? "on" : "off");
}

void GkSleep::note_debug_error() {
  if (this->debug_state_received_ || this->debug_state_warned_)
    return;
  this->debug_state_warned_ = true;
  ESP_LOGW(TAG,
           "Home Assistant did not answer the garage_keypad.get_settings action. Check that \"Allow the device to "
           "perform Home Assistant actions\" is on and that the Garage Keypad integration is 0.4.6 or later and set "
           "up. Using the saved setting: %s.",
           this->debug_ ? "on" : "off");
}

void GkSleep::log_boot_() {
  if (this->boot_logged_)
    return;
  this->boot_logged_ = true;
  for (const auto &note : this->boot_notes_)
    ESP_LOGI(TAG, "%s", note.c_str());
}

size_t GkSleep::other_clients_() const {
  if (api::global_api_server == nullptr)
    return 0;
  size_t clients = 0;
  for (const auto &client : api::global_api_server->active_clients()) {
    if (client && client->is_authenticated())
      clients++;
  }
  return clients > 1 ? clients - 1 : 0;
}

void GkSleep::loop() {
  const uint32_t now = millis();

  if (!this->first_loop_done_) {
    this->first_loop_done_ = true;
    this->first_loop_ms_ = now;
    if (this->service_session_)
      ESP_LOGI(TAG, "Started by power-on or a reset. Staying awake for %" PRIu32 " s so it can be updated or watched.",
               this->service_ms_ / 1000);
  }

  // Hand on the key that woke us, unless the keypad component saw it itself
  if (this->wake_key_ != 0 && now - this->first_loop_ms_ >= WAKE_KEY_GRACE_MS) {
    const uint8_t key = this->wake_key_;
    const bool seen = this->wake_key_seen_;
    this->wake_key_ = 0;
    if (!seen) {
      this->last_activity_ = now;
      if (this->debug_)
        ESP_LOGI(TAG, "Key pressed: %c (the key that woke it)", key);
      this->wake_key_trigger_.trigger(key);
    }
  }

  if (this->connected_at_ == 0 && api::global_api_server != nullptr && api::global_api_server->is_connected()) {
    this->connected_at_ = now;
    if (this->debug_)
      ESP_LOGI(TAG, "Connected to Home Assistant %" PRIu32 " ms after power-on", now);
  }

  // Home Assistant subscribes to entity states. A log viewer or an upload does not, so this tells them apart.
  if (this->ha_connected_at_ == 0 && api::global_api_server != nullptr &&
      api::global_api_server->is_connected_with_state_subscription())
    this->ha_connected_at_ = now;

  if (!this->debug_state_received_) {
    if (this->ha_connected_at_ == 0) {
      // Only some other client has connected so far
      if (this->connected_at_ != 0 && !this->ha_missing_warned_ && now - this->connected_at_ >= HA_CONNECT_WAIT_MS) {
        this->ha_missing_warned_ = true;
        ESP_LOGW(TAG,
                 "Home Assistant has not connected yet, so the Debug mode setting cannot reach the keypad. Using the "
                 "saved setting: %s. Check that the keypad is online in Home Assistant.",
                 this->debug_ ? "on" : "off");
      }
    } else if (!this->debug_state_warned_ && now - this->ha_connected_at_ >= DEBUG_STATE_WAIT_MS) {
      // Home Assistant normally answers the get_settings action within a second of connecting
      this->debug_state_warned_ = true;
      ESP_LOGW(TAG,
               "Home Assistant is connected but sent no Debug mode setting. Check that the Garage Keypad integration "
               "is 0.4.6 or later and set up. Using the saved setting: %s.",
               this->debug_ ? "on" : "off");
    }
  }

  if (this->sleeping_ || static_cast<int32_t>(now - this->next_check_) < 0)
    return;
  this->next_check_ = now + CHECK_EVERY_MS;

  // A log viewer or an upload is connected besides Home Assistant: stay awake while it is
  if (this->other_clients_() > 0) {
    if (this->other_client_since_ == 0)
      this->other_client_since_ = now;
    // A quick status check from the ESPHome dashboard does not count, a log viewer or an upload does
    if (now - this->other_client_since_ >= OTHER_CLIENT_MIN_MS) {
      if (!this->other_client_held_) {
        this->other_client_held_ = true;
        ESP_LOGI(TAG, "Another client is connected. Staying awake while it is connected.");
      }
      this->last_activity_ = now;
    }
  } else {
    if (this->other_client_held_)
      ESP_LOGI(TAG, "Another client disconnected.");
    this->other_client_held_ = false;
    this->other_client_since_ = 0;
  }

  if (!this->should_sleep_(now))
    return;

  // Never sleep with a key held down: it would wake the chip again straight away
  if (this->key_is_down_()) {
    if (this->stuck_since_ == 0)
      this->stuck_since_ = now;
    if (now - this->stuck_since_ < STUCK_KEY_MS)
      return;
    ESP_LOGW(TAG, "A key has been held for a minute. Sleeping on a timer until it is released.");
    this->timer_only_ = true;
  } else {
    this->stuck_since_ = 0;
  }

  this->sleeping_ = true;
  ESP_LOGI(TAG, "Idle, going to sleep");
  this->deep_sleep_->begin_sleep(false);
}

bool GkSleep::should_sleep_(uint32_t now) {
  if (this->ota_active_ || this->wake_key_ != 0)
    return false;
  if (this->service_session_ && now < this->service_ms_)
    return false;
  const bool cap_due = now - this->last_activity_ >= MAX_AWAKE_MS;
  bool idle_due;
  if (this->connected_at_ != 0) {
    // Give a console time to connect: the window starts when Home Assistant does
    idle_due = now - std::max(this->last_activity_, this->connected_at_) >= this->awake_ms_;
  } else {
    idle_due = cap_due;  // never connected: do not drain the battery waiting
  }
  if (!idle_due)
    return false;
  if (!cap_due && this->busy_check_ && this->busy_check_())
    return false;
  return true;
}

// Runs after everything has shut down cleanly, just before the chip sleeps
void GkSleep::on_powerdown() {
  if (this->sleeping_)
    this->configure_wake_pins_();
}

void GkSleep::configure_wake_pins_() {
  if (this->timer_only_) {
    esp_sleep_enable_timer_wakeup(STUCK_KEY_SLEEP_US);
    return;
  }
  uint64_t mask = 0;
  for (auto pin : this->rows_) {
    const auto gpio = static_cast<gpio_num_t>(pin);
    rtc_gpio_init(gpio);
    rtc_gpio_set_direction(gpio, RTC_GPIO_MODE_OUTPUT_ONLY);
    rtc_gpio_pullup_dis(gpio);
    rtc_gpio_pulldown_dis(gpio);
    rtc_gpio_set_level(gpio, 1);
    rtc_gpio_hold_en(gpio);
  }
  for (auto pin : this->columns_) {
    const auto gpio = static_cast<gpio_num_t>(pin);
    rtc_gpio_init(gpio);
    rtc_gpio_set_direction(gpio, RTC_GPIO_MODE_INPUT_ONLY);
    rtc_gpio_pullup_dis(gpio);
    rtc_gpio_pulldown_en(gpio);
    rtc_gpio_hold_en(gpio);
    mask |= 1ULL << pin;
  }
  esp_sleep_enable_ext1_wakeup(mask, ESP_EXT1_WAKEUP_ANY_HIGH);
  // The pull-downs live in the RTC peripherals, which must stay powered
  esp_sleep_pd_config(ESP_PD_DOMAIN_RTC_PERIPH, ESP_PD_OPTION_ON);
}

#ifdef USE_OTA_STATE_LISTENER
void GkSleep::on_ota_global_state(ota::OTAState state, float progress, uint8_t error, ota::OTAComponent *component) {
  this->ota_active_ = state == ota::OTA_STARTED || state == ota::OTA_IN_PROGRESS;
  this->last_activity_ = millis();
}
#endif

void GkSleep::dump_config() {
  ESP_LOGCONFIG(TAG,
                "Keypad sleep:\n"
                "  Enabled: %s\n"
                "  Awake time: %" PRIu32 " ms\n"
                "  Service time: %" PRIu32 " ms",
                YESNO(this->enabled_), this->awake_ms_, this->service_ms_);
}

}  // namespace esphome::gk_sleep
