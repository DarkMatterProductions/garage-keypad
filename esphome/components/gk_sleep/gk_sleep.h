#pragma once

#include <functional>
#include <string>
#include <vector>

#include "esphome/components/deep_sleep/deep_sleep_component.h"
#ifdef USE_OTA_STATE_LISTENER
#include "esphome/components/ota/ota_backend.h"
#endif
#include "esphome/core/automation.h"
#include "esphome/core/component.h"

namespace esphome::gk_sleep {

// Puts the keypad into deep sleep when it has been idle, wakes it when a key is
// pressed, and works out which key that was.
//
// While asleep, the four row pins are held high and the four column pins are
// pulled down. A key press joins a high row to its column, the column goes
// high, and that wakes the chip. The wake-up reboots the chip, so the finger
// has to still be on the key for the matrix to be read again. Early in the
// boot, each row is driven in turn to find the key. If the finger has already
// lifted, only the column is known and the key is not counted.
class GkSleep : public Component
#ifdef USE_OTA_STATE_LISTENER
    ,
                public ota::OTAGlobalStateListener
#endif
{
 public:
  void set_enabled(bool enabled) { this->enabled_ = enabled; }
  void set_rows(const std::vector<uint8_t> &rows) { this->rows_ = rows; }
  void set_columns(const std::vector<uint8_t> &columns) { this->columns_ = columns; }
  void set_keys(const std::string &keys) { this->keys_ = keys; }
  void set_awake_time(uint32_t ms) { this->awake_ms_ = ms; }
  // The Home Assistant entity the debug setting comes from (only used in log messages)
  // How long a start by power-on or reset stays awake (0 turns this off)
  void set_service_time(uint32_t ms) { this->service_ms_ = ms; }
  void set_debug_entity(const std::string &entity) { this->debug_entity_ = entity; }
  void set_deep_sleep(deep_sleep::DeepSleepComponent *sleeper) { this->deep_sleep_ = sleeper; }
  void set_busy_check(std::function<bool()> &&check) { this->busy_check_ = std::move(check); }
  Trigger<uint8_t> *get_wake_key_trigger() { return &this->wake_key_trigger_; }

  // Called for every key the keypad reports. Keeps the device awake.
  void note_key(uint8_t key);
  // Turns key and wake logging on or off. Turning it on prints what is known
  // about this boot.
  void set_debug(bool debug);
  // Called when Home Assistant has sent the debug setting. Always logged, so a
  // missing or wrong setting can be seen without Debug mode being on.
  void note_debug_state(bool debug);

  void setup() override;
  void loop() override;
  void dump_config() override;
  void on_powerdown() override;
  float get_setup_priority() const override { return setup_priority::HARDWARE; }

#ifdef USE_OTA_STATE_LISTENER
  void on_ota_global_state(ota::OTAState state, float progress, uint8_t error, ota::OTAComponent *component) override;
#endif

 protected:
  void release_pins_();
  int scan_for_key_();
  bool key_is_down_();
  void restore_keypad_pins_();
  bool should_sleep_(uint32_t now);
  void configure_wake_pins_();
  void log_boot_();
  // Authenticated API clients besides the first one: a log viewer or an upload (short checks are ignored by the caller)
  size_t other_clients_() const;

  bool enabled_{true};
  std::vector<uint8_t> rows_;
  std::vector<uint8_t> columns_;
  std::string keys_;
  uint32_t awake_ms_{10000};
  uint32_t service_ms_{300000};
  deep_sleep::DeepSleepComponent *deep_sleep_{nullptr};
  std::function<bool()> busy_check_{};
  Trigger<uint8_t> wake_key_trigger_;

  std::string debug_entity_;
  bool debug_{false};
  bool debug_state_received_{false};
  bool debug_state_warned_{false};
  bool boot_logged_{false};
  bool service_session_{false};
  bool ha_missing_warned_{false};
  uint32_t ha_connected_at_{0};
  uint32_t other_client_since_{0};
  bool other_client_held_{false};
  std::vector<std::string> boot_notes_;

  // The key that woke the keypad, until it has been handed on (0 if none)
  uint8_t wake_key_{0};
  bool wake_key_seen_{false};
  bool first_loop_done_{false};
  uint32_t first_loop_ms_{0};

  uint32_t last_activity_{0};
  uint32_t connected_at_{0};
  uint32_t next_check_{0};
  uint32_t stuck_since_{0};
  bool ota_active_{false};
  bool sleeping_{false};
  bool timer_only_{false};  // a stuck key: sleep on a timer so it cannot wake the chip over and over
};

}  // namespace esphome::gk_sleep
