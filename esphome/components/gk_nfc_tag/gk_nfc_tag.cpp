#include "gk_nfc_tag.h"

#include <algorithm>
#include <cstring>

#include "esphome/core/hal.h"
#include "esphome/core/log.h"

namespace esphome::gk_nfc_tag {

static const char *const TAG = "gk_nfc_tag";

// ST25DV, I2C address 0x53: user memory and dynamic registers
static const uint16_t REG_EH_CTRL_DYN = 0x2002;
static const uint8_t BIT_FIELD_ON = 1 << 2;

static const size_t CHUNK = 16;
static const uint32_t WRITE_DELAY_MS = 30;  // EEPROM programming time per chunk
static const uint32_t RETRY_MS = 250;
static const uint32_t POLL_MS = 20;
static const uint32_t NEW_TAP_GAP_MS = 1500;  // field must be gone this long

static void add_record(std::vector<uint8_t> &out, uint8_t header, const std::string &type,
                       const std::string &payload) {
  out.push_back(header);
  out.push_back(type.size());
  out.push_back(payload.size());
  out.insert(out.end(), type.begin(), type.end());
  out.insert(out.end(), payload.begin(), payload.end());
}

void GkNfcTag::build_image_() {
  std::vector<uint8_t> msg;
  // URI record; prefix code 0x02 means "https://www."
  std::string uri(1, '\x02');
  uri += "home-assistant.io/tag/" + this->tag_id_;
  add_record(msg, 0x91, "U", uri);  // first record, short, well-known type
  // Android Application Records, matching what the HA app writes itself
  add_record(msg, 0x14, "android.com:pkg", "io.homeassistant.companion.android");
  add_record(msg, 0x54, "android.com:pkg", "io.homeassistant.companion.android.minimal");

  // Capability container, then an NDEF TLV and terminator
  this->image_ = {0xE1, 0x40, 0x3F, 0x00, 0x03, static_cast<uint8_t>(msg.size())};
  this->image_.insert(this->image_.end(), msg.begin(), msg.end());
  this->image_.push_back(0xFE);
}

void GkNfcTag::setup() { this->build_image_(); }

void GkNfcTag::loop() {
  const uint32_t now = millis();
  if (this->state_ == State::READY) {
    this->watch_field_(now);
  } else {
    this->provision_(now);
  }
}

void GkNfcTag::provision_(uint32_t now) {
  if (static_cast<int32_t>(now - this->next_action_) < 0)
    return;

  if (this->state_ == State::CHECK) {
    std::vector<uint8_t> current(this->image_.size());
    if (this->read_register16(0, current.data(), current.size()) != i2c::ERROR_OK) {
      this->status_set_warning();
      this->next_action_ = now + RETRY_MS;
      return;
    }
    if (current == this->image_) {
      ESP_LOGD(TAG, "Tag content verified");
      this->status_clear_warning();
      this->state_ = State::READY;
      return;
    }
    ESP_LOGI(TAG, "Writing tag content");
    this->offset_ = 0;
    this->state_ = State::WRITE;
    return;
  }

  const size_t len = std::min(CHUNK, this->image_.size() - this->offset_);
  if (this->write_register16(this->offset_, this->image_.data() + this->offset_, len) != i2c::ERROR_OK) {
    // Busy, for example because a phone is talking to the tag
    this->status_set_warning();
    this->next_action_ = now + RETRY_MS;
    return;
  }
  this->offset_ += len;
  this->next_action_ = now + WRITE_DELAY_MS;
  if (this->offset_ >= this->image_.size())
    this->state_ = State::CHECK;  // read back to verify
}

void GkNfcTag::watch_field_(uint32_t now) {
  if (now - this->last_poll_ < POLL_MS)
    return;
  this->last_poll_ = now;

  uint8_t value = 0;
  if (this->read_register16(REG_EH_CTRL_DYN, &value, 1) != i2c::ERROR_OK)
    return;  // never treat a failed read as a tap
  const bool field = (value & BIT_FIELD_ON) != 0;

  // A field already present at startup is not a new tap
  if (!this->field_baseline_) {
    this->field_baseline_ = true;
    if (field) {
      this->field_seen_ = true;
      this->last_field_ = now;
      this->verify_due_ = true;
    }
    return;
  }
  if (!field) {
    // A phone can also write to the tag, so check it again once it has left
    if (this->verify_due_ && now - this->last_field_ >= NEW_TAP_GAP_MS) {
      this->verify_due_ = false;
      this->state_ = State::CHECK;
    }
    return;
  }

  const bool new_tap = !this->field_seen_ || (now - this->last_field_ >= NEW_TAP_GAP_MS);
  this->field_seen_ = true;
  this->last_field_ = now;
  this->verify_due_ = true;
  if (new_tap) {
    ESP_LOGI(TAG, "Phone detected");
    this->tap_trigger_.trigger(this->tag_id_);
  }
}

void GkNfcTag::dump_config() {
  ESP_LOGCONFIG(TAG, "Garage keypad NFC tag:\n  Tag ID: %s", this->tag_id_.c_str());
  LOG_I2C_DEVICE(this);
}

}  // namespace esphome::gk_nfc_tag
