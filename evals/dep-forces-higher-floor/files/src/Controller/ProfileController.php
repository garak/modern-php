<?php

namespace Acme\Portal\Controller;

use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\Response;

class ProfileController
{
    const ROLE_GUEST = 'guest';
    const ROLE_MEMBER = 'member';
    const ROLE_ADMIN = 'admin';

    /** @var ProfileRepository */
    private $profiles;

    /** @var Mailer|null */
    private $mailer;

    public function __construct(ProfileRepository $profiles, Mailer $mailer = null)
    {
        $this->profiles = $profiles;
        $this->mailer = $mailer;
    }

    public function show(Request $request): Response
    {
        $id = $request->query->get('id');
        $profile = $this->profiles->find($id);
        if ($profile === null) {
            return new Response('Not found', 404);
        }

        switch ($profile->getRole()) {
            case self::ROLE_ADMIN:
                $badge = 'Administrator';
                break;
            case self::ROLE_MEMBER:
                $badge = 'Member';
                break;
            default:
                $badge = 'Guest';
        }

        $isStaff = strpos($profile->getEmail(), '@acme.test') !== false;
        $city = $profile->getAddress() !== null ? $profile->getAddress()->getCity() : null;

        return new Response("Profile ${id}: {$badge}" . ($isStaff ? ' (staff)' : '') . ($city ? " from {$city}" : ''));
    }

    public function notify(int $id): void
    {
        if ($this->mailer !== null) {
            $this->mailer->send(Closure::fromCallable([$this, 'renderMail']), $id);
        }
    }

    private function renderMail(int $id): string
    {
        return 'Hello ' . $id;
    }
}
