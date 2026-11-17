#include "kid_app/freertos_pet_scene_mailbox.h"

#include "esp_timer.h"

namespace kid_app {

bool FreertosPetSceneMailbox::Initialize() {
    if (latest_) return false;
    latest_ = xQueueCreate(1, sizeof(PublishedScene));
    return latest_ != nullptr;
}

bool FreertosPetSceneMailbox::Publish(const SceneModel& scene) {
    if (!latest_) return false;
    const PublishedScene next{scene, esp_timer_get_time()};
    return xQueueOverwrite(latest_, &next) == pdPASS;
}

bool FreertosPetSceneMailbox::Receive(SceneModel* scene, int64_t* published_us,
                                     TickType_t timeout_ticks) {
    PublishedScene next{};
    if (!latest_ || !scene || !published_us ||
        xQueueReceive(latest_, &next, timeout_ticks) != pdPASS) return false;
    *scene = next.scene;
    *published_us = next.published_us;
    return true;
}

void FreertosPetSceneMailbox::OnCommit(
    const PetEvent&, PumpResult result, const PetEffects& effects,
    const PetSnapshot& snapshot, void* context) {
    auto* self = static_cast<FreertosPetSceneMailbox*>(context);
    if (!self || result != PumpResult::Committed || !effects.repaint) return;
    self->Publish(PetScenePresenter::Present(snapshot));
}

}  // namespace kid_app
