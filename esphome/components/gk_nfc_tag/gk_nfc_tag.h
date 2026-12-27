#pragma once

#include <string>
#include <vector>

#include "esphome/components/i2c/i2c.h"
#include "esphome/core/automation.h"
#include "esphome/core/component.h"

namespace esphome::gk_nfc_tag {

// Writes a Home Assistant tag URL to an ST25DV (only when it differs, to
// spare the EEPROM), then watches for a phone's RF field. The content is
// checked again after each phone leaves.
class GkNfcTag : public Component, public i2c::I2CDevice {
 public:
  void set_tag_id(const std::string &tag_id) { this->tag_id_ = tag_id; }
  Trigger<std::string> *get_tap_trigger() { return &this->tap_trigger_; }

  // True while the chip is being written, or a phone is at the tag or has only
  // just left. Cutting power then could leave half-written tag content, so the
  // sleep logic waits. A missing chip is not busy.
  bool is_busy() const { return this->state_ == State::WRITE || this->verify_due_; }

  void setup() override;
  void loop() override;
  void dump_config() override;

 protected:
  void build_image_();
  void provision_(uint32_t now);
  void watch_field_(uint32_t now);

  enum class State : uint8_t { CHECK, WRITE, READY };

  std::string tag_id_;
  std::vector<uint8_t> image_;
  Trigger<std::string> tap_trigger_;
  State state_{State::CHECK};
  size_t offset_{0};
  uint32_t next_action_{0};
  uint32_t last_poll_{0};
  uint32_t last_field_{0};
  bool field_seen_{false};
  bool field_baseline_{false};
  bool verify_due_{false};
};

}  // namespace esphome::gk_nfc_tag
